export function parseCountdown(time: string): number {
  const parts = time.split(':').map(Number)
  if (parts.length !== 3 || parts.some((item) => Number.isNaN(item))) return 0
  const [hours, minutes, seconds] = parts
  return hours * 3600 + minutes * 60 + seconds
}

export function formatCountdown(totalSeconds: number): string {
  const seconds = Math.max(0, totalSeconds)
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor((seconds % 3600) / 60)
  const restSeconds = seconds % 60

  return `${String(hours).padStart(2, '0')}:${String(minutes).padStart(2, '0')}:${String(restSeconds).padStart(2, '0')}`
}
