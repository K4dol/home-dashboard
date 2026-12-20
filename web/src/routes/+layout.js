// Reine Client-App: keine Daten zur Build-Zeit, alles über /api mit Login.
export const ssr = false;
export const prerender = true;
// /energie/ → build/energie/index.html, damit FastAPI StaticFiles direkt ausliefert
export const trailingSlash = 'always';
