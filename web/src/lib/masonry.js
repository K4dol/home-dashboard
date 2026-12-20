// Mehrspaltiges Kartenraster ohne Lücken: jedes Kind belegt so viele 4-px-Zeilen, wie es hoch ist,
// damit unter niedrigen Karten keine Lücke bis zum Nachbarn bleibt. Einspaltig bleibt alles normal.
const ROW = 4;

/** Svelte-Action für ein Raster wie `.columns` */
export function masonry(grid) {
  grid.classList.remove('masonry');
  const gap = parseFloat(getComputedStyle(grid).rowGap) || 0;
  const fit = () => {
    const cols = getComputedStyle(grid).gridTemplateColumns.split(' ').length;
    const on = cols > 1;
    grid.classList.toggle('masonry', on);
    grid.style.setProperty('--masonry-gap', `${gap}px`);
    for (const el of grid.children) {
      const h = on ? el.getBoundingClientRect().height : 0;
      el.style.gridRowEnd = h > 0 ? `span ${Math.ceil((h + gap) / ROW)}` : '';
    }
  };
  const ro = new ResizeObserver(fit);
  const watch = () => {
    ro.observe(grid);
    for (const el of grid.children) ro.observe(el);
  };
  const mo = new MutationObserver(() => {
    watch();
    fit();
  });
  watch();
  mo.observe(grid, { childList: true });
  return {
    destroy() {
      ro.disconnect();
      mo.disconnect();
    }
  };
}
