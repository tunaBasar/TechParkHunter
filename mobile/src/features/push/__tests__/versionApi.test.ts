import { pushApi } from '../api';

const mockRequest = jest.fn();
jest.mock('@/api/client', () => ({ qs: () => '', request: (...a: unknown[]) => mockRequest(...a) }));

test('sürüm kontrolü variant göndermez', () => {
  pushApi.version();
  expect(mockRequest.mock.calls[0][1]).toBe('/app/version');
});
