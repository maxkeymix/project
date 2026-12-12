import { describe, expect, it } from 'vitest'

const normalize = (value: string) => value.trim().replace(/âˆ’/g, '-').replace(',', '.').replace(/\s+/g, '').toLowerCase()
const matches = (actual: string, expected: string) => {
  const a = normalize(actual), b = normalize(expected)
  if (a && b && Number.isFinite(Number(a)) && Number.isFinite(Number(b))) return Number(a) === Number(b)
  return a === b
}

describe('Ð¾Ñ‚Ð²ÐµÑ‚Ñ‹ Ð´Ð¸Ð°Ð³Ð½Ð¾ÑÑ‚Ð¸ÐºÐ¸', () => {
  it('Ð¿Ð¾Ð½Ð¸Ð¼Ð°ÐµÑ‚ Ð´ÐµÑÑÑ‚Ð¸Ñ‡Ð½ÑƒÑŽ Ð·Ð°Ð¿ÑÑ‚ÑƒÑŽ Ð¸ Ð·Ð½Ð°Ðº Ð¼Ð¸Ð½ÑƒÑ', () => {
    expect(matches(' 2,0 ', '2')).toBe(true)
    expect(matches('âˆ’2', '-2.0')).toBe(true)
  })
  it('Ð½Ðµ Ð¿Ñ€Ð¸Ð½Ð¸Ð¼Ð°ÐµÑ‚ Ð½ÐµÐ²ÐµÑ€Ð½Ð¾Ðµ Ñ‡Ð¸ÑÐ»Ð¾ Ð¸ ÑƒÑ‡Ð¸Ñ‚Ñ‹Ð²Ð°ÐµÑ‚ Ñ‚ÐµÐºÑÑ‚ Ð±ÐµÐ· Ñ€ÐµÐ³Ð¸ÑÑ‚Ñ€Ð°', () => {
    expect(matches('4', '5')).toBe(false)
    expect(matches(' RANGE ', 'range')).toBe(true)
  })
})
