import adapter from '@sveltejs/adapter-static';

export default {
  kit: {
    // 200.html: app shell for pages that are built at runtime (room tabs, plugin pages);
    // the backend serves it for unknown paths
    adapter: adapter({ pages: 'build', assets: 'build', fallback: '200.html', strict: true })
  }
};
