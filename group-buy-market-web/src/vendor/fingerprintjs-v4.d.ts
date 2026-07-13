interface FingerprintResult {
  visitorId: string
}

interface FingerprintAgent {
  get(): Promise<FingerprintResult>
}

declare const FingerprintJS: {
  load(): Promise<FingerprintAgent>
}

export default FingerprintJS
