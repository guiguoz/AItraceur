/**
 * Valeurs de référence FFCO pour les circuits couleurs.
 * Ordre FFCO : Vert (TD1) → Noir (TD5).
 * Source : Guide de mise en place des circuits de couleur FFCO éd. déc. 2024 ;
 *          RTS CO éd. déc. 2025 §3.2.2 d ; correspondance TD provisoire (plan phase 1).
 */
export const FALLBACK_COLOR = {
  Vert:   { target_length_m: 2250,  technical_level: 'TD1', target_controls: 8  },
  Bleu:   { target_length_m: 2500,  technical_level: 'TD2', target_controls: 10 },
  Jaune:  { target_length_m: 3000,  technical_level: 'TD3', target_controls: 12 },
  Orange: { target_length_m: 3500,  technical_level: 'TD4', target_controls: 15 },
  Violet: { target_length_m: 5000,  technical_level: 'TD5', target_controls: 18 },
  Noir:   { target_length_m: 5000,  technical_level: 'TD5', target_controls: 22 },
}
