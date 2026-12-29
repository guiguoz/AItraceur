/**
 * Nouveau générateur (étape 6.8) : propositions, pas à pas, vérification d'un circuit dessiné.
 */

import { useEffect, useMemo, useRef, useState } from 'react'
import { alternativesAt, buildCatalog, checkCourse, legWays, nextLegs, noteChoice, proposeCourses } from '../../services/apiV2.js'
import {
  catalogTexts, courseRequest, drawnControls, editorControls, missingText, parseCount, progressText, totalsTexts,
} from '../../services/courses.js'
import { townWays } from '../../services/legs.js'
import { limitText, mapLimit, paceCategory, paceWarning } from '../../services/levels.js'
import LegCard from './LegCard.jsx'
import RulePage from './RulePage.jsx'

const MODES = [
  { id: 'propose', label: 'Proposer', button: 'Proposer trois circuits' },
  { id: 'step', label: 'Pas à pas', button: 'Chercher les bonnes jambes' },
  { id: 'check', label: 'Vérifier', button: 'Vérifier mon circuit' },
]

/**
 * @param {{
 *   mapId: string,
 *   revision: string,                       change quand la lecture, les observations ou le relief changent
 *   circuit: object,                        circuit ouvert : niveau, catégorie, départ, arrivée, postes
 *   paces: Array,                           allure des catégories dans ce format
 *   alongside?: string[],                   mode compétition : catégories des circuits qui partagent cette recherche
 *   mapLevel: object|null,                  niveau maximal de la carte
 *   onAdopt: (controls: Array, color: string) => void,  remplace les postes du circuit ouvert, et sa couleur
 *   onDisplay: (shown: object|null) => void,  { course, legIndex, options, ways } à dessiner
 * }} props
 */
export default function CoursePanel({ mapId, revision, circuit, paces, alongside, mapLevel = null, onAdopt, onDisplay }) {
  const [mode, setMode] = useState('propose')
  const [timed, setTimed] = useState(true)
  const [count, setCount] = useState('')
  const [progress, setProgress] = useState(null)
  const [error, setError] = useState(null)
  const [found, setFound] = useState(null)       // propositions : { brief, result, index, locked }
  const [walk, setWalk] = useState(null)         // pas à pas : { brief, catalog, start, placed, options, toFinish }
  const [checked, setChecked] = useState(null)
  const [legIndex, setLegIndex] = useState(null)
  const [ways, setWays] = useState(null)         // en ville : les itinéraires de la jambe choisie
  const [seed, setSeed] = useState(0)
  const run = useRef(0)                          // un calcul abandonné ne doit plus rien afficher

  const category = timed ? paceCategory(paces, circuit) : null
  const pace = paces.find((p) => p.category === category)
  const nControls = parseCount(count)
  const missing = missingText(circuit.controls)
    ?? (mode === 'check' && !drawnControls(circuit).length ? 'Dessinez au moins un poste (outil « Poste »).' : null)
    ?? (nControls === undefined ? 'Nombre de postes : écrivez « 15 » ou « 12-18 ».' : null)

  const forget = () => {
    run.current += 1
    setProgress(null); setError(null); setFound(null); setWalk(null); setChecked(null); setLegIndex(null)
  }
  // Autre carte, autre circuit ou autre niveau : les résultats ne valent plus rien.
  useEffect(forget, [mapId, revision, circuit.id, circuit.format, circuit.color, mode])
  useEffect(() => () => { run.current += 1 }, [])
  // Un poste ajouté ou retiré : le verdict parlait d'un autre circuit.
  useEffect(() => { if (mode === 'check') forget() }, [circuit.controls])

  // Mémorisé : un nouvel objet à chaque rendu relancerait l'affichage sans fin.
  const walked = useMemo(() => walk && walkedCourse(walk), [walk])
  const course = mode === 'propose' ? found?.result.courses[found.index]
    : mode === 'check' ? checked : walked
  const options = mode === 'step' ? walk?.options : null
  const level = { propose: found?.result, step: walk?.catalog, check: checked }[mode]?.level
  const warning = level ? levelWarning(level) : mapLimit(mapLevel, circuit)?.text
  // En forêt, un seul itinéraire suffit pour l'instant (traceur, 28 décembre 2026).
  useEffect(() => {
    setWays(null)
    const to = legIndex != null && (options ? options[legIndex]?.to : course?.controls[legIndex + 1])
    const from = options ? course?.controls.at(-1) : course?.controls[legIndex]
    if (circuit.format !== 'sprint' || !to || !from) return undefined
    let current = true
    legWays(mapId, from, to, circuit.format)
      .then((facts) => { if (current) setWays(townWays(facts)) })
      .catch((e) => { if (current) setError(e.message) })
    return () => { current = false }
  }, [mapId, circuit.format, course, legIndex, options])
  useEffect(() => {
    onDisplay(course ? { course, legIndex, options, ways } : null)
  }, [course, legIndex, options, ways, onDisplay])
  useEffect(() => () => onDisplay(null), [onDisplay])

  /** Lance un calcul ; son résultat est ignoré si le traceur est passé à autre chose. */
  const start = async (work) => {
    forget()
    const mine = run.current
    const isCurrent = () => run.current === mine
    setProgress({ stage_fr: 'Préparation de la carte' })
    try {
      await work({ onProgress: setProgress, isCurrent })
    } catch (e) {
      if (isCurrent()) setError(e.message)
    } finally {
      if (isCurrent()) setProgress(null)
    }
  }

  const request = (locked = [], newSeed = 0) => courseRequest(circuit, { paces, timed, nControls, locked, seed: newSeed, alongside })

  const propose = (locked = []) => start(async (options) => {
    const brief = request(locked, seed)
    setSeed(seed + 1)
    const result = await proposeCourses(mapId, brief, options)
    if (result) setFound({ brief: allowed(brief, result), result, index: 0, locked })
  })

  const walkFrom = async (state, placed, isCurrent = () => true) => {
    const next = await nextLegs(mapId, state.catalog.catalog_id, state.brief, placed.map((leg) => leg.to.site_id))
    if (isCurrent()) { setWalk({ ...state, placed, options: next.legs, toFinish: next.to_finish }); setLegIndex(null) }
  }

  const beginWalk = () => start(async (options) => {
    const brief = request()
    const catalog = await buildCatalog(mapId, brief, options)
    if (catalog) await walkFrom({ brief: allowed(brief, catalog), catalog, start: brief.start.lnglat }, [], options.isCurrent)
  })

  const check = () => start(async (options) => {
    const brief = request()
    const result = await checkCourse(mapId, brief, drawnControls(circuit), options)
    if (!result) return
    setChecked({ ...result, ...result.totals })
    noteChoice(mapId, allowed(brief, result), { kind: 'checked', siteIds: siteIds(result), ok: result.ok })
  })

  const quietly = (work) => work().catch((e) => setError(e.message))

  return (
    <div className="text-xs space-y-3 text-gray-200">
      <div className="grid grid-cols-3 gap-1" role="tablist">
        {MODES.map(({ id, label }) => (
          <button key={id} role="tab" aria-selected={mode === id} onClick={() => setMode(id)}
            className={`py-1.5 rounded border ${mode === id ? 'bg-blue-600 border-blue-400 text-white' : 'border-gray-600 text-gray-300 hover:bg-gray-600'}`}>
            {label}
          </button>
        ))}
      </div>

      <fieldset className="space-y-1">
        <legend className="text-gray-400">Longueur du circuit</legend>
        <label className="flex items-center gap-2">
          <input type="radio" checked={timed} onChange={() => setTimed(true)} />
          Temps du vainqueur {paceCategory(paces, circuit)}
        </label>
        <label className="flex items-center gap-2">
          <input type="radio" checked={!timed} onChange={() => setTimed(false)} />
          Distance de la couleur (guide FFCO)
        </label>
      </fieldset>
      <label className="flex items-center gap-2">
        Nombre de postes
        <input value={count} onChange={(e) => setCount(e.target.value)} placeholder="auto"
          className="w-20 bg-gray-700 border border-gray-500 rounded px-2 py-1" />
      </label>
      {pace && paceWarning(pace) && <p className="text-amber-400">{paceWarning(pace)}</p>}

      <button
        onClick={{ propose: () => propose(), step: beginWalk, check }[mode]}
        disabled={Boolean(missing || progress)}
        className="w-full px-3 py-2 rounded bg-blue-600 hover:bg-blue-500 text-white font-medium disabled:opacity-50"
      >
        {found && mode === 'propose' ? 'Proposer trois autres circuits' : MODES.find((m) => m.id === mode).button}
      </button>
      {missing && <p className="text-gray-400">{missing}</p>}
      {progress && (
        <div className="flex justify-between gap-2 text-blue-400">
          <span role="status">{progressText(progress)}</span>
          <button onClick={forget} className="underline">Arrêter</button>
        </div>
      )}
      {progress && mode !== 'check' && <p className="text-gray-400">La première recherche prend deux à trois minutes ; les suivantes, moins d’une minute.</p>}
      {error && <p role="alert" className="text-red-400">{error}</p>}

      {warning && <p role="alert" className="text-amber-400">{warning}</p>}

      {mode === 'propose' && found && (
        <Proposals
          {...found} category={found.brief.category} legIndex={legIndex} onLeg={setLegIndex}
          onIndex={(index) => { setFound({ ...found, index }); setLegIndex(null) }}
          onLock={(id) => setFound({
            ...found, locked: found.locked.includes(id) ? found.locked.filter((x) => x !== id) : [...found.locked, id],
          })}
          onRetry={() => propose(orderedLocks(found))}
          onReplace={(place) => quietly(async () => {
            const current = found.result.courses[found.index]
            const { courses } = await alternativesAt(
              mapId, found.result.catalog.catalog_id, found.brief, siteIds(current), place)
            if (!courses.length) { setError(`Aucun autre emplacement ne convient pour le poste ${place}.`); return }
            setError(null)
            noteChoice(mapId, found.brief, { kind: 'replaced', siteIds: siteIds(courses[0]), offered: [siteIds(current)], place })
            const list = found.result.courses.map((c, i) => (i === found.index ? courses[0] : c))
            setFound({ ...found, result: { ...found.result, courses: list } })
            setLegIndex(place - 1)
          })}
          onAdopt={() => {
            const chosen = found.result.courses[found.index]
            const offered = found.result.courses.filter((c) => c !== chosen).map(siteIds)
            noteChoice(mapId, found.brief, { kind: 'adopted', siteIds: siteIds(chosen), offered })
            onAdopt(editorControls(chosen), found.brief.color)
          }}
        />
      )}
      {mode === 'step' && walk && (
        <Walk
          {...walk} legIndex={legIndex} onLook={setLegIndex}
          onAdd={(leg) => quietly(() => {
            const from = walk.placed.at(-1)?.to.site_id ?? 'depart'
            const offered = walk.options.filter((o) => o !== leg).map((o) => [from, o.to.site_id])
            noteChoice(mapId, walk.brief, { kind: 'leg_chosen', siteIds: [from, leg.to.site_id], offered })
            return walkFrom(walk, [...walk.placed, leg])
          })}
          onBack={() => quietly(() => walkFrom(walk, walk.placed.slice(0, -1)))}
          onFinish={() => onAdopt(editorControls(walkedCourse({ ...walk, placed: [...walk.placed, walk.toFinish] })), walk.brief.color)}
        />
      )}
      {mode === 'check' && checked && <Verdict checked={checked} category={category} legIndex={legIndex} onLeg={setLegIndex} />}
    </div>
  )
}

/** La demande, à la couleur que le serveur a retenue : une carte trop facile n'en permet pas toujours le noir. */
const allowed = (brief, { level }) => ({ ...brief, color: level.color })

/** Ce que le serveur dit d'un circuit qui n'a pas la couleur demandée. */
const levelWarning = ({ asked, color, reason_fr }) => (asked === color ? null : limitText(asked, color, reason_fr))

const siteIds = (course) => course.controls.map((c) => c.site_id)

/** Postes verrouillés, dans l'ordre où le circuit affiché les visite. */
function orderedLocks({ result, index, locked }) {
  const visited = result.courses[index]?.controls.map((c) => c.site_id) ?? []
  return visited.filter((id) => locked.includes(id))
}

/** Circuit en cours de construction, au même format qu'une proposition. */
function walkedCourse({ start, placed }) {
  return { controls: [{ site_id: 'depart', lnglat: start }, ...placed.map((leg) => leg.to)], legs: placed, open: true }
}

const legTitle = (i, last) => `${i === 0 ? 'Départ' : `Poste ${i}`} → ${i === last ? 'arrivée' : `poste ${i + 1}`}`

export function Proposals({
  result, index, locked, category, legIndex, onIndex, onLeg, onLock, onRetry, onReplace, onAdopt,
}) {
  const course = result.courses[index]
  return (
    <div className="space-y-2">
      <p className="text-gray-400">Demandé : {result.target.text_fr} ({result.target.source_fr}).</p>
      {result.reason_fr && <p className="text-amber-400">{result.reason_fr}</p>}
      {course && (
        <>
          <div className="flex gap-1" role="tablist" aria-label="Circuits proposés">
            {result.courses.map((_, i) => (
              <button key={i} role="tab" aria-selected={i === index} onClick={() => onIndex(i)}
                className={`flex-1 py-1 rounded border ${i === index ? 'bg-blue-600 border-blue-400 text-white' : 'border-gray-600'}`}>
                Circuit {i + 1}
              </button>
            ))}
          </div>
          <Totals course={course} category={category} />
          <button onClick={onAdopt} className="w-full px-3 py-2 rounded bg-green-700 hover:bg-green-600 text-white font-medium">
            Adopter ce circuit
          </button>
          {locked.length > 0 && (
            <button onClick={onRetry} className="w-full px-3 py-2 rounded border border-gray-500 hover:bg-gray-600">
              Reproposer en gardant {locked.length} poste{locked.length > 1 ? 's' : ''}
            </button>
          )}
          <ol className="space-y-1">
            {course.legs.map((leg, i) => {
              const last = i === course.legs.length - 1
              const id = leg.to.site_id
              return (
                <LegCard key={`${id}-${i}`} title={legTitle(i, course.legs.length - 1)} leg={leg} marked={last}
                  selected={i === legIndex} onSelect={() => onLeg(i === legIndex ? null : i)}>
                  {!last && (
                    <span className="flex gap-3 mt-1 text-blue-300">
                      <button onClick={() => onReplace(i + 1)} className="underline" disabled={locked.includes(id)}>Un autre poste {i + 1}</button>
                      <button onClick={() => onLock(id)} aria-pressed={locked.includes(id)} className="underline">
                        {locked.includes(id) ? 'Ne plus garder' : 'Garder ce poste'}
                      </button>
                    </span>
                  )}
                </LegCard>
              )
            })}
          </ol>
        </>
      )}
      <Search catalog={result.catalog} />
    </div>
  )
}

function Walk({ catalog, placed, options, toFinish, legIndex, onLook, onAdd, onBack, onFinish }) {
  return (
    <div className="space-y-2">
      <p>{placed.length ? `${placed.length} poste${placed.length > 1 ? 's' : ''} posé${placed.length > 1 ? 's' : ''}.` : 'Choisissez la première jambe.'}</p>
      <div className="flex gap-3 text-blue-300">
        {placed.length > 0 && <button onClick={onBack} className="underline">Retirer le dernier</button>}
        {toFinish && <button onClick={onFinish} className="underline">Finir ici et adopter le circuit</button>}
      </div>
      {!options.length && <p className="text-amber-400">Aucune autre jambe ne convient au départ de ce poste.</p>}
      <ol className="space-y-1">
        {options.map((leg, i) => (
          <LegCard key={leg.to.site_id} title={`${i + 1}. ${leg.to.label_fr}`} leg={leg}
            selected={i === legIndex} onSelect={() => onLook(i === legIndex ? null : i)}>
            <button onClick={() => onAdd(leg)} className="mt-1 underline text-blue-300">Ajouter ce poste</button>
          </LegCard>
        ))}
      </ol>
      <Search catalog={catalog} />
    </div>
  )
}

export function Verdict({ checked, category, legIndex, onLeg }) {
  const nBad = checked.legs.filter((leg) => !leg.ok).length
  return (
    <div className="space-y-2">
      <p className={`font-semibold ${checked.ok ? 'text-green-400' : 'text-amber-300'}`}>
        {checked.ok ? 'Le circuit respecte les règles vérifiées.'
          : [nBad && `${nBad} jambe${nBad > 1 ? 's' : ''} à revoir`, checked.violations.length && `${checked.violations.length} règle${checked.violations.length > 1 ? 's' : ''} de circuit non respectée${checked.violations.length > 1 ? 's' : ''}`]
            .filter(Boolean).join(', ')}
      </p>
      {checked.totals && <Totals course={checked.totals} category={category} />}
      <ul className="space-y-1">
        {checked.violations.map((v) => (
          <li key={v.detail_fr} className="p-2 rounded border border-red-500">
            {v.detail_fr}<span className="block text-gray-400">{v.source_fr} <RulePage url={v.source_url} /></span>
          </li>
        ))}
      </ul>
      {checked.remarks?.length > 0 && (
        <section aria-label="À regarder" className="space-y-1">
          <p className="font-semibold text-gray-200">À regarder avant de valider</p>
          <ul className="space-y-1">
            {checked.remarks.map((r) => (
              <li key={r.detail_fr} className="p-2 rounded border border-amber-500">
                {r.detail_fr}<span className="block text-gray-400">{r.source_fr} <RulePage url={r.source_url} /></span>
              </li>
            ))}
          </ul>
        </section>
      )}
      <ol className="space-y-1">
        {checked.legs.map((leg, i) => (
          <LegCard key={i} title={legTitle(i, checked.legs.length - 1)} leg={leg} marked={i === checked.legs.length - 1}
            selected={i === legIndex} onSelect={() => onLeg(i === legIndex ? null : i)} />
        ))}
      </ol>
    </div>
  )
}

function Totals({ course, category }) {
  return (
    <>
      <p>{totalsTexts(course, category).join(' · ')}</p>
      {course.warnings.map((text) => <p key={text} className="text-amber-400">{text}</p>)}
    </>
  )
}

function Search({ catalog }) {
  return (
    <details className="text-gray-400">
      <summary>Ce que la recherche a trouvé</summary>
      <ul>{catalogTexts(catalog).map((text) => <li key={text}>{text}</li>)}</ul>
    </details>
  )
}
