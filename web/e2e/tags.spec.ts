import { test, expect, type Page } from 'playwright/test'

/** Requer front + API configurados (modo demo não persiste etiquetas). */
test.skip(!process.env.E2E_BASE_URL, 'Defina E2E_BASE_URL com front e API configurados')

const EMAIL = process.env.E2E_EMAIL ?? 'admin@myxml.com.br'
const SENHA = process.env.E2E_PASSWORD ?? 'admin123'

async function login(page: Page) {
  await page.goto('/login')
  if (await page.getByLabel('E-mail').isVisible().catch(() => false)) {
    await page.getByLabel('E-mail').fill(EMAIL)
    await page.getByLabel('Senha').fill(SENHA)
    await page.getByRole('button', { name: 'Continuar' }).click()
  }
  await page.goto('/documentos/nfce')
  await expect(page.getByRole('heading', { name: 'NFC-e' })).toBeVisible()
}

test.beforeEach(async ({ page }) => {
  await login(page)
})

async function selecionarPrimeiraNota(page: Page) {
  await page.getByRole('checkbox', { name: /^Selecionar \d/ }).first().check()
}

test('aplica etiqueta em lote com feedback e Desfazer', async ({ page }) => {
  await expect(page.getByRole('button', { name: 'Etiquetas' })).toBeDisabled()
  await selecionarPrimeiraNota(page)
  await page.getByRole('button', { name: 'Etiquetas' }).click()
  const painel = page.getByRole('menu', { name: 'Etiquetas' })
  await expect(painel).toBeVisible()
  const linha = painel.getByRole('checkbox').first()
  await linha.click()
  await expect(linha).toHaveAttribute('aria-checked', 'true')
  const aplicar = painel.getByRole('button', { name: /^Aplicar .* a 1 nota/ })
  await expect(aplicar).toBeEnabled()
  await aplicar.click()
  await expect(page.getByRole('button', { name: 'Desfazer' })).toBeVisible({ timeout: 10_000 })
})

test('remove etiqueta desmarcando a linha', async ({ page }) => {
  await selecionarPrimeiraNota(page)
  await page.getByRole('button', { name: 'Etiquetas' }).click()
  const painel = page.getByRole('menu', { name: 'Etiquetas' })
  const linha = painel.getByRole('checkbox').first()
  if ((await linha.getAttribute('aria-checked')) === 'false') await linha.click()
  await painel.getByRole('button', { name: /^Aplicar .* a 1 nota/ }).click()
  await expect(page.getByRole('button', { name: 'Desfazer' })).toBeVisible()
  await page.getByRole('button', { name: 'Etiquetas' }).click()
  await painel.getByRole('checkbox').first().click() // desmarca = remove
  await painel.getByRole('button', { name: /^Remover .* de 1 nota/ }).click()
  await expect(page.getByRole('button', { name: 'Desfazer' })).toBeVisible()
})

test('filtra por Sem etiqueta e persiste na URL', async ({ page }) => {
  await page.getByRole('button', { name: /Abrir filtros avançados/ }).click()
  const dialog = page.getByRole('dialog', { name: 'Filtros avançados' })
  await dialog.getByLabel('Sem etiqueta').check()
  await dialog.getByRole('button', { name: 'Aplicar' }).click()
  await expect.poll(() => page.url()).toContain('untagged=true')
  await expect(page.getByText('Sem etiqueta', { exact: true }).first()).toBeVisible()
})

test('cria uma etiqueta pelo gerenciador', async ({ page }) => {
  await selecionarPrimeiraNota(page)
  await page.getByRole('button', { name: 'Etiquetas' }).click()
  await page.getByRole('button', { name: 'Gerenciar etiquetas' }).click()
  await page.getByRole('button', { name: 'Nova etiqueta' }).click()
  const modal = page.getByRole('dialog', { name: 'Nova etiqueta' })
  await modal.getByLabel('Nome').fill('E2E')
  await modal.getByRole('button', { name: 'Cor #3b82f6' }).click()
  await modal.getByRole('button', { name: 'Criar etiqueta' }).click()
  await expect(page.getByText('Etiqueta criada')).toBeVisible()
})
