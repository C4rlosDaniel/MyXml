import { useCallback, useState } from 'react'

export type SelecaoModo = 'manual' | 'todas'

export interface SelecaoDocumentosState {
  modo: SelecaoModo
  idsSelecionados: Set<string>
  idsExcluidos: Set<string>
}

export function useSelecaoDocumentos() {
  const [state, setState] = useState<SelecaoDocumentosState>({
    modo: 'manual',
    idsSelecionados: new Set(),
    idsExcluidos: new Set(),
  })

  const limpar = useCallback(() => {
    setState({ modo: 'manual', idsSelecionados: new Set(), idsExcluidos: new Set() })
  }, [])

  const isSelected = useCallback((id: string) => {
    return state.modo === 'todas' ? !state.idsExcluidos.has(id) : state.idsSelecionados.has(id)
  }, [state])

  const toggleOne = useCallback((id: string, checked?: boolean) => {
    setState((prev) => {
      if (prev.modo === 'todas') {
        const next = new Set(prev.idsExcluidos)
        const shouldSelect = checked ?? next.has(id) // if excluded, selecting means remove exclusion
        if (shouldSelect) next.delete(id)
        else next.add(id)
        return { ...prev, idsExcluidos: next }
      }
      const next = new Set(prev.idsSelecionados)
      const shouldSelect = checked ?? !next.has(id)
      if (shouldSelect) next.add(id)
      else next.delete(id)
      return { ...prev, idsSelecionados: next }
    })
  }, [])

  const toggleAll = useCallback((totalFiltrado: number) => {
    setState((prev) => {
      const selectedCount = prev.modo === 'todas'
        ? Math.max(0, totalFiltrado - prev.idsExcluidos.size)
        : prev.idsSelecionados.size
      const allSelected = totalFiltrado > 0 && selectedCount >= totalFiltrado
      if (allSelected) {
        return { modo: 'manual', idsSelecionados: new Set(), idsExcluidos: new Set() }
      }
      // mark all: no IDs fetch, just mode switch
      return { modo: 'todas', idsSelecionados: new Set(), idsExcluidos: new Set() }
    })
  }, [])

  const selectedCount = useCallback((totalFiltrado: number) => {
    return state.modo === 'todas'
      ? Math.max(0, totalFiltrado - state.idsExcluidos.size)
      : state.idsSelecionados.size
  }, [state])

  return { state, limpar, isSelected, toggleOne, toggleAll, selectedCount }
}
