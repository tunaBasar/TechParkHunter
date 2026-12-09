import { pushApi } from '../api';

const mockRequest = jest.fn();
jest.mock('@/api/client', () => ({ qs: () => '', request: (...a: unknown[]) => mockRequest(...a) }));

test('normal derleme parametresiz, bildirimli derleme variant=notify', () => {
  pushApi.version();
  expect(mockRequest.mock.calls[0][1]).toBe('/app/version');
  pushApi.version('notify');
  expect(mockRequest.mock.calls[1][1]).toBe('/app/version?variant=notify');
});
