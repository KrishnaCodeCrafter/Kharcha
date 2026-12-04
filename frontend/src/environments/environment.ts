export const environment = {
  production: false,
  /** Relative so the dev proxy (proxy.conf.json) and production Nginx both route /api to FastAPI. */
  apiBaseUrl: '/api/v1',
};
