import { Loader2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Button, Input, Modal, useToast } from '@/design-system'
import type { Tag } from '@/services/tags.service'
import { TAG_PALETTE } from '@/features/documentos/documentConfig'
import { useTagCrud } from './useTags'
import { TagChip } from './TagChip'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  companyId: string
  tag?: Tag | null
  existing: Tag[]
  initialName?: string
  onSaved?: (tag: Tag) => void
}

const HEX = /^#[0-9A-Fa-f]{6}$/

/** Criação/edição com nome único (case-insensitive), 12 cores + hex e preview do chip. */
export function TagFormModal({ open, onOpenChange, companyId, tag, existing, initialName = '', onSaved }: Props) {
  const toast = useToast()
  const CRUD = useTagCrud(companyId)
  const [name, setName] = useState('')
  const [color, setColor] = useState(TAG_PALETTE[5])
  const [erro, setErro] = useState<string | null>(null)
  const [salvando, setSalvando] = useState(false)

  useEffect(() => {
    if (!open) return
    setName(tag?.name ?? initialName)
    setColor(tag?.color ?? TAG_PALETTE[5])
    setErro(null)
  }, [open, tag, initialName])

  async function salvar() {
    const limpo = name.trim().replace(/\s+/g, ' ')
    if (!limpo) return setErro('Informe o nome da etiqueta.')
    if (limpo.length > 30) return setErro('O nome deve ter até 30 caracteres.')
    if (existing.some((t) => t.id !== tag?.id && t.name.trim().toLocaleLowerCase() === limpo.toLocaleLowerCase())) {
      return setErro('Já existe uma etiqueta com esse nome.')
    }
    const cor = color.trim().toUpperCase()
    if (!HEX.test(cor)) return setErro('Cor inválida. Use #RRGGBB.')

    setErro(null)
    setSalvando(true)
    try {
      const salvo = tag
        ? await CRUD.atualizar.mutateAsync({ id: tag.id, name: limpo, color: cor })
        : await CRUD.criar.mutateAsync({ name: limpo, color: cor })
      toast.success(tag ? 'Etiqueta atualizada' : 'Etiqueta criada')
      onSaved?.(salvo)
      onOpenChange(false)
    } catch (e: unknown) {
      const mensagem = e instanceof Error ? e.message : 'Não foi possível salvar.'
      setErro(/já existe|duplic/i.test(mensagem) ? 'Já existe uma etiqueta com esse nome.' : mensagem)
    } finally {
      setSalvando(false)
    }
  }

  return (
    <Modal
      open={open}
      onOpenChange={onOpenChange}
      title={tag ? 'Editar etiqueta' : 'Nova etiqueta'}
      description="O nome é único por empresa (sem diferenciar maiúsculas/minúsculas)."
    >
      <div className="space-y-4">
        <div>
          <Input
            id="tag-nome"
            label="Nome"
            value={name}
            maxLength={30}
            onChange={(e) => setName(e.target.value)}
            placeholder="Ex.: BAR"
            aria-invalid={Boolean(erro)}
            aria-describedby={erro ? 'tag-erro' : undefined}
          />
          <p className="mt-1 text-right text-[10px] text-[var(--ink-muted)]">{name.length}/30</p>
        </div>

        <fieldset>
          <legend className="mb-2 text-xs text-[var(--ink-muted)]">Cor</legend>
          <div className="flex flex-wrap gap-2" aria-label="Paleta de cores">
            {TAG_PALETTE.map((cor) => (
              <button
                key={cor}
                type="button"
                aria-label={`Cor ${cor}`}
                aria-pressed={color.toUpperCase() === cor.toUpperCase()}
                title={cor}
                onClick={() => setColor(cor)}
                className={`h-7 w-7 rounded-full border-2 focus-ring ${color.toUpperCase() === cor.toUpperCase() ? 'border-txt-primary ring-2 ring-accent' : 'border-transparent'}`}
                style={{ background: cor }}
              />
            ))}
          </div>
          <div className="mt-2 flex items-center gap-2">
            <label htmlFor="tag-hex" className="text-xs text-[var(--ink-muted)]">Hex</label>
            <input
              id="tag-hex"
              value={color}
              onChange={(e) => setColor(e.target.value)}
              maxLength={7}
              className="field h-9 w-28 rounded-sm px-2 font-mono text-xs"
            />
          </div>
        </fieldset>

        <div>
          <p className="mb-1 text-xs text-[var(--ink-muted)]">Pré-visualização</p>
          <TagChip tag={{ id: 'preview', name: name.trim() || 'Etiqueta', color }} />
        </div>

        {erro && <p id="tag-erro" role="alert" className="text-xs text-danger-fg">{erro}</p>}

        <div className="flex justify-end gap-2 border-t pt-4">
          <Button variant="ghost" onClick={() => onOpenChange(false)}>Cancelar</Button>
          <Button disabled={salvando} onClick={() => void salvar()}>
            {salvando && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
            {tag ? 'Salvar' : 'Criar etiqueta'}
          </Button>
        </div>
      </div>
    </Modal>
  )
}
