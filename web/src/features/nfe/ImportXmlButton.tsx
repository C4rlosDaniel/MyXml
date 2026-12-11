import { Upload } from 'lucide-react'
import { useRef, useState, type ChangeEvent } from 'react'
import { Button, useToast } from '@/design-system'
import { nfeService } from '@/services/nfe.service'

const MAX_BYTES = 2 * 1024 * 1024

type Props = {
  companyId: string
  onImported?: () => void
  disabled?: boolean
  fullWidth?: boolean
  label?: string
}

/**
 * Importa XMLs de NF-e (emitida ou recebida) pelo endpoint /nfe/import-xml.
 * A classificação emitida/recebida é feita no backend pelo CNPJ do emitente.
 */
export function ImportXmlButton({
  companyId,
  onImported,
  disabled,
  fullWidth,
  label = 'Importar XML',
}: Props) {
  const inputRef = useRef<HTMLInputElement>(null)
  const { success, error: showError, info } = useToast()
  const [importing, setImporting] = useState(false)
  const [progresso, setProgresso] = useState({ atual: 0, total: 0 })

  const abrir = () => {
    if (!companyId) {
      info('Selecione uma empresa.')
      return
    }
    inputRef.current?.click()
  }

  const importar = async (event: ChangeEvent<HTMLInputElement>) => {
    const arquivos = Array.from(event.target.files ?? [])
    event.target.value = ''
    if (!companyId || arquivos.length === 0) return

    setImporting(true)
    let importados = 0
    const falhas: string[] = []
    const avisos = new Set<string>()

    for (let indice = 0; indice < arquivos.length; indice += 1) {
      const arquivo = arquivos[indice]
      setProgresso({ atual: indice + 1, total: arquivos.length })
      if (arquivo.size > MAX_BYTES) {
        falhas.push(`${arquivo.name}: acima de 2 MB`)
        continue
      }
      try {
        const xml = await arquivo.text()
        const resultado = await nfeService.importXml(companyId, xml)
        if (resultado?.ok) {
          importados += 1
          for (const aviso of resultado.avisos ?? []) avisos.add(aviso)
        } else {
          falhas.push(`${arquivo.name}: não importado`)
        }
      } catch (err) {
        falhas.push(`${arquivo.name}: ${err instanceof Error ? err.message : 'falha ao importar'}`)
      }
    }

    setImporting(false)
    setProgresso({ atual: 0, total: 0 })

    if (importados > 0) {
      success(
        `${importados} XML(s) importado(s)`,
        'A nota já aparece na aba de consulta correspondente.',
      )
      onImported?.()
    }
    if (avisos.size > 0) info('XML importado com aviso', Array.from(avisos)[0])
    if (falhas.length > 0) {
      showError(`${falhas.length} XML(s) não importado(s)`, falhas.slice(0, 3).join(' • '))
    }
  }

  return (
    <>
      <input
        ref={inputRef}
        type="file"
        accept=".xml,application/xml,text/xml"
        multiple
        className="hidden"
        onChange={importar}
      />
      <Button
        type="button"
        variant="secondary"
        fullWidth={fullWidth}
        loading={importing}
        loadingText={
          progresso.total ? `Importando ${progresso.atual}/${progresso.total}...` : 'Importando...'
        }
        disabled={disabled || !companyId}
        onClick={abrir}
      >
        <Upload className="h-4 w-4" /> {label}
      </Button>
    </>
  )
}
