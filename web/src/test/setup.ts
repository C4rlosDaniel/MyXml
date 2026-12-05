import '@testing-library/jest-dom/vitest'

Object.defineProperty(navigator, 'clipboard', {
  configurable: true,
  value: {
    writeText: () => Promise.resolve(),
    readText: () => Promise.resolve(''),
  },
})
