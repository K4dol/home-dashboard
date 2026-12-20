// Daily energy balance from the meters (HA statistics): grid, PV strings, battery, heat pump and
// car (modules energy, heating, car). Home = PV + import − export + battery out − battery in;
// conversion losses are part of it.
import { byDay, cached, dayStart } from './stats.js';
import { load } from './session.svelte.js';
import { ent, items, list } from './config.svelte.js';

const slug = (s, n) => (s ?? '').toLowerCase().replace(/[^a-z0-9]+/g, '_').replace(/^_|_$/g, '') || `s${n}`;

/** PV strings: { key, name, ids (meters), power (sensors) } */
export const pvStrings = () =>
  items('energy', 'pv_strings').map((p, n) => ({ key: slug(p.name, n), name: p.name ?? `PV ${n + 1}`, ids: list(p.energy), power: list(p.power) }));

/** Meters of the balance; missing ones count as 0 (import/export/battery as unknown) */
const meters = () =>
  Object.fromEntries(
    Object.entries({
      imp: ent('energy', 'grid_import_energy'),
      exp: ent('energy', 'grid_export_energy'),
      chg: ent('energy', 'battery_charge_energy'),
      dis: ent('energy', 'battery_discharge_energy'),
      wp: ent('heating', 'energy_used'),
      car: ent('car', 'energy')
    }).filter(([, id]) => id)
  );

const stats = (ids, days) =>
  cached(`/statistics?entity_id=${ids.join(',')}&hours=${days * 24}&period=day&types=change`, load);

// Zähler, die zurückgesetzt wurden, liefern negative Tage: die zählen nicht. HA liefert auch den
// angefangenen heutigen Tag – der fällt weg, sonst wäre „Gestern“ heute und Summen zu klein.
const clean = (rows) => {
  const today = dayStart(Date.now());
  return new Map([...byDay(rows)].filter(([t, v]) => v >= 0 && t < today));
};

/** [{ t, imp, exp, chg, dis, wp, car, pv: { carport, … }, pvSum, home, self }] je Tag, ohne heute */
export async function energyDays(days = 30) {
  const PV = pvStrings();
  const METER = meters();
  const pvIds = PV.flatMap((p) => p.ids);
  const none = Promise.resolve({});
  const [a, b] = await Promise.all([pvIds.length ? stats(pvIds, days) : none, Object.keys(METER).length ? stats(Object.values(METER), days) : none]);
  const m = {};
  for (const id of pvIds) m[id] = clean(a[id]);
  for (const id of Object.values(METER)) m[id] = clean(b[id]);
  const all = [...new Set(Object.values(m).flatMap((x) => [...x.keys()]))].sort((x, y) => x - y);
  return all
    .map((t) => {
      const v = (id) => m[id].get(t);
      const pv = Object.fromEntries(PV.map((p) => [p.key, p.ids.reduce((s, id) => s + (v(id) ?? 0), 0)]));
      const pvSum = Object.values(pv).reduce((s, x) => s + x, 0);
      const r = Object.fromEntries(['imp', 'exp', 'chg', 'dis', 'wp', 'car'].map((k) => [k, METER[k] ? v(METER[k]) : 0]));
      // Without grid meters no balance for the day; without a battery it counts as 0
      const complete = r.imp != null && r.exp != null && r.chg != null && r.dis != null;
      const home = complete ? Math.max(0, pvSum + r.imp - r.exp + r.dis - r.chg) : null;
      return { t, ...r, pv, pvSum, home, self: home != null ? Math.max(0, home - r.imp) : null };
    })
    .slice(-days);
}

export const sum = (rows, k) => rows.reduce((s, r) => s + (r[k] ?? 0), 0);

// Single consumers (plugs, sub meters): meter `id`, power `power`. `in` = part of another
// consumer's meter and taken off there (consumers → part_of in the configuration).
export const devices = () => {
  const all = items('energy', 'consumers').filter((d) => d.energy);
  const keys = all.map((d, n) => slug(d.name, n));
  return all.map((d, n) => {
    const parent = d.part_of ? all.findIndex((x) => x.name === d.part_of) : -1;
    return { key: keys[n], name: d.name ?? d.energy, id: d.energy, power: d.power, in: parent >= 0 ? keys[parent] : undefined };
  });
};

/** Map Tag → { server, buero, … } in kWh, ohne heute; enthaltene Zähler schon abgezogen */
export async function deviceDays(days = 30) {
  const DEVICES = devices();
  if (!DEVICES.length) return new Map();
  const data = await stats(DEVICES.map((d) => d.id), days);
  const m = Object.fromEntries(DEVICES.map((d) => [d.key, clean(data[d.id])]));
  const out = new Map();
  for (const d of DEVICES) for (const [t, v] of m[d.key]) (out.get(t) ?? out.set(t, {}).get(t))[d.key] = v;
  for (const row of out.values())
    for (const d of DEVICES) if (d.in && row[d.in] != null) row[d.in] = Math.max(0, row[d.in] - (row[d.key] ?? 0));
  return out;
}
