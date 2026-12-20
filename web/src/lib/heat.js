// Wärmepumpe: aus Messwerten abgeleitete Größen

/**
 * Wärmeleistung im Heizwasserkreis in kW: Durchfluss (l/min) × Spreizung (K) × 4,18 kJ/(kg·K).
 * Unter 0,2 l/min oder ohne positive Spreizung keine Leistung.
 */
export function heatPowerKw(flow, supply, ret) {
  if (flow == null || supply == null || ret == null) return null;
  if (flow < 0.2) return 0;
  return Math.max(0, ((flow / 60) * (supply - ret) * 4.18));
}
