interface FingerprintResult {
  visitorId: string
}

interface FingerprintAgent {
  get(): Promise<FingerprintResult>
}

interface FingerprintModule {
  default: {
    load(): Promise<FingerprintAgent>
  }
}

export async function getVisitorId(): Promise<string> {
  const vendorPath = '/vendor/fingerprintjs-v4.js'
  const fingerprintModule = (await import(/* @vite-ignore */ vendorPath)) as FingerprintModule
  const fp = await fingerprintModule.default.load()
  const result = await fp.get()
  return result.visitorId
}
