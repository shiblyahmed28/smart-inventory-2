import { HttpResponse, http } from 'msw';
import { setupServer } from 'msw/node';

/** MSW server shared by the unit tests. Handlers are added per test; unhandled requests fail the test. */
export const server = setupServer(
  // what the signed-in shell asks for on every page
  http.get('*/api/v1/notifications/unread-count/', () => HttpResponse.json({ count: 0 })),
  http.get('*/api/v1/terminology/', () => HttpResponse.json([])),
  http.get('*/api/v1/display-settings/', () =>
    HttpResponse.json({ date_format: 'DD/MM/YYYY', bangla_digits: true }),
  ),
  http.get('*/api/v1/organization-logo/', () => new HttpResponse(null, { status: 204 })),
);
