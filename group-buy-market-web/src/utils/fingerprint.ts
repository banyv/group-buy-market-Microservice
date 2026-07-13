export async function getVisitorId(): Promise<string> {
  const fingerprintModule = await import('@/vendor/fingerprintjs-v4.js')
  const fp = await fingerprintModule.default.load()
  const result = await fp.get()
  return result.visitorId
}
