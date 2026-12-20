<script>
  import { t } from '$lib/i18n.svelte.js';
  // Raster mit Karten in eigener Reihenfolge. Die Karten (Widget, Section) melden sich hier an;
  // die Reihenfolge setzt CSS `order`, die Karten selbst bleiben, wo Svelte sie hingelegt hat.
  // Beim Anordnen schrumpft jede Karte auf ihre Titelzeile mit Griff und Pfeilen.
  import { setContext, tick } from 'svelte';
  import { arrange, merge, setOrder } from '$lib/arrange.svelte.js';
  import { masonry } from '$lib/masonry.js';
  import * as i from '$lib/icons.js';
  import Icon from './Icon.svelte';

  let { page, class: cls = 'columns', children } = $props();

  let items = $state([]);
  let seq = 0;
  let grid = $state();
  let dragging = $state(null);

  const defaults = $derived([...items].sort((a, b) => a.seq - b.seq).map((w) => w.key));
  const order = $derived(merge(arrange.orders[page], defaults));
  const editing = $derived(arrange.editing && arrange.page === page);

  $effect(() => {
    arrange.page = page;
    return () => {
      if (arrange.page === page) {
        arrange.page = null;
        arrange.editing = false;
      }
    };
  });

  // Gleiche Titel auf einer Seite: Schlüssel bekommen eine Nummer
  function register(base) {
    let key = base;
    for (let n = 2; items.some((w) => w.key === key); n++) key = `${base} ${n}`;
    const entry = { key, seq: seq++ };
    items.push(entry);
    return {
      key,
      off: () => (items = items.filter((w) => w.seq !== entry.seq))
    };
  }

  // Karten gleiten an ihren neuen Platz statt zu springen (FLIP)
  async function reorder(next) {
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const before = new Map(widgets().map((el) => [el, el.getBoundingClientRect()]));
    setOrder(page, next);
    await tick();
    if (reduce) return;
    for (const [el, a] of before) {
      const b = el.getBoundingClientRect();
      const dx = a.left - b.left;
      const dy = a.top - b.top;
      if (dx || dy) el.animate([{ transform: `translate(${dx}px, ${dy}px)` }, { transform: 'none' }], { duration: 200, easing: 'cubic-bezier(0.2, 0.8, 0.2, 1)' });
    }
  }

  function move(key, delta) {
    const from = order.indexOf(key);
    const to = from + delta;
    if (to < 0 || to >= order.length) return;
    const next = [...order];
    next.splice(from, 1);
    next.splice(to, 0, key);
    reorder(next);
  }

  const widgets = () => (grid ? [...grid.querySelectorAll(':scope > [data-widget]')] : []);

  // ---- Ziehen am Griff: Maus und Finger gleich (Pointer Events) ------------------------------
  let pointerY = 0;
  let pointerX = 0;
  let frame = 0;

  function grab(key, e) {
    if (e.pointerType === 'mouse' && e.button !== 0) return;
    e.preventDefault();
    e.currentTarget.setPointerCapture(e.pointerId);
    dragging = key;
    pointerX = e.clientX;
    pointerY = e.clientY;
    frame = requestAnimationFrame(follow);
  }

  function drag(e) {
    if (!dragging) return;
    pointerX = e.clientX;
    pointerY = e.clientY;
  }

  function drop() {
    dragging = null;
    cancelAnimationFrame(frame);
  }

  let busy = false;
  async function follow() {
    if (!dragging) return;
    // Am oberen/unteren Rand mitscrollen; unten liegt am Handy die Tab-Leiste
    const edge = 90;
    const bottom = innerHeight - (innerWidth < 1024 ? 70 : 0);
    if (pointerY < edge) scrollBy(0, -Math.ceil((edge - pointerY) / 6));
    else if (pointerY > bottom - edge) scrollBy(0, Math.ceil((pointerY - (bottom - edge)) / 6));
    // Karte unter dem Finger: dort hinein schieben
    if (!busy) {
      const hit = widgets().find((el) => {
        const r = el.getBoundingClientRect();
        return pointerX >= r.left && pointerX <= r.right && pointerY >= r.top && pointerY <= r.bottom;
      });
      const target = hit?.dataset.widget;
      if (target && target !== dragging) {
        const next = order.filter((k) => k !== dragging);
        next.splice(order.indexOf(target), 0, dragging);
        busy = true;
        // Warten, bis die Karten an ihrem Platz sind, sonst pendelt es zwischen zwei Plätzen
        reorder(next).then(() => setTimeout(() => (busy = false), 160));
      }
    }
    frame = requestAnimationFrame(follow);
  }

  setContext('arrange', {
    register,
    rank: (key) => order.indexOf(key) + 1,
    first: (key) => order[0] === key,
    last: (key) => order.at(-1) === key,
    get editing() {
      return editing;
    },
    get dragging() {
      return dragging;
    },
    move,
    grab,
    drag,
    drop
  });
</script>

{#if editing}
  <div class="toolbar card" role="status">
    <p><Icon path={i.mdiDragVertical} /> {t('Karten am Griff ziehen oder mit den Pfeilen verschieben.')}</p>
    <div class="buttons">
      <button onclick={() => reorder(null)} disabled={!arrange.orders[page]}>
        <Icon path={i.mdiRestore} /> {t('Zurücksetzen')}
      </button>
      <button class="primary" onclick={() => (arrange.editing = false)}>
        <Icon path={i.mdiCheck} /> {t('Fertig')}
      </button>
    </div>
  </div>
{/if}

<div class={cls} class:editing class:sorting={!!dragging} bind:this={grid} use:masonry>
  {@render children()}
</div>

<style>
  .toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 0.6rem 1rem;
    margin-bottom: 0.75rem;
    border-left: 4px solid var(--chapter);
  }
  .toolbar p { display: flex; align-items: center; gap: 0.45rem; margin: 0; font-size: 0.9rem; }
  .toolbar p :global(svg) { color: var(--muted); }
  .buttons { display: flex; gap: 0.5rem; margin-left: auto; }
  .buttons button { display: inline-flex; align-items: center; gap: 0.35rem; }
  .sorting { user-select: none; -webkit-user-select: none; }
</style>
