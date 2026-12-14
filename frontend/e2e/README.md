# UrbanFlow browser tests

These Playwright tests exercise the actual React application in Chromium. They
verify browser-visible behaviour such as entering credentials, submitting the
staff sign-in form, displaying authentication errors, entering commuter route
coordinates and rendering a route response.

The browser tests stub API responses at the network boundary. They validate the
frontend's request/response handling and user interactions, but do not claim to
validate the live backend, database, geocoder, GPS hardware or camera hardware.
Backend authentication is covered separately by HTTP-level pytest tests against
the isolated CI PostgreSQL database.

Run locally:

```bash
cd frontend
npm install
npx playwright install chromium
npm run test:e2e
```

The tests use clearly synthetic fixture identities and route data. They do not
require production credentials and must not be pointed at a production API.
Failure screenshots, videos and traces are retained by Playwright in its
standard test-results directory.
