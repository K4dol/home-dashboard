// Tabs come from the configuration at runtime: the page is not prerendered, the backend serves
// the app shell (fallback) for /rooms/<tab>/.
export const prerender = false;

export const load = ({ params }) => ({ tabId: params.tab });
