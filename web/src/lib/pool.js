// Pool winter mode: the flag lives in HA (role "winter"), switched from here. Turning it on
// stops the automations, resets the timers and switches the pump off; the flag comes last, so
// the card only folds once everything worked – if a step fails, just switch again.
import { ent, ents } from './config.svelte.js';
import { call, isOn } from './ha.svelte.js';

export const winterEntity = () => ent('pool', 'winter');
export const poolWinter = () => !!winterEntity() && isOn(winterEntity());

export async function setPoolWinter(on) {
  const flag = winterEntity();
  const automations = ents('pool', 'automations');
  const timers = ents('pool', 'timers');
  const pump = ent('pool', 'pump');
  if (!on) {
    if (automations.length && !(await call('automation', 'turn_on', automations))) return;
    await call('input_boolean', 'turn_off', flag);
    return;
  }
  // The pump must go off too, without the automations nobody switches it off anymore; timers
  // back to the start, so a full run-time budget is ready in spring.
  if (automations.length && !(await call('automation', 'turn_off', automations))) return;
  if (timers.length && !(await call('timer', 'cancel', timers))) return;
  if (pump && !(await call('switch', 'turn_off', pump))) return;
  await call('input_boolean', 'turn_on', flag);
}
