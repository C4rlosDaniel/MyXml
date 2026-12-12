import { useRef, type ChangeEvent, type ComponentProps } from 'react'
import { Input } from '@/design-system'
import { maskCnpj, onlyDigits } from '@/lib/masks'

type CnpjInputProps = Omit<ComponentProps<typeof Input>, 'value' | 'onChange' | 'type'> & {
  value: string
  /** Recebe somente os dígitos do CNPJ (sem máscara). */
  onValueChange: (digits: string) => void
}

function countDigits(value: string): number {
  return value.replace(/\D/g, '').length
}

/** Posição do cursor logo após o enésimo dígito do valor mascarado. */
function caretForDigits(masked: string, digitCount: number): number {
  if (digitCount <= 0) return 0
  let seen = 0
  for (let index = 0; index < masked.length; index += 1) {
    if (/\d/.test(masked[index])) {
      seen += 1
      if (seen === digitCount) return index + 1
    }
  }
  return masked.length
}

/**
 * Input de CNPJ com máscara que preserva a posição do cursor.
 * Evita o "salto" para o final ao apagar/colar números no meio do campo e
 * permite apagar também os separadores da máscara (., /, -).
 */
export function CnpjInput({ value, onValueChange, ...props }: CnpjInputProps) {
  const inputRef = useRef<HTMLInputElement>(null)
  const digits = onlyDigits(value).slice(0, 14)
  const masked = maskCnpj(digits)

  const handleChange = (event: ChangeEvent<HTMLInputElement>) => {
    const input = event.target
    const rawValue = input.value
    const rawCaret = input.selectionStart ?? rawValue.length
    const inputType = (event.nativeEvent as InputEvent).inputType

    let nextDigits = onlyDigits(rawValue)
    let digitsBeforeCaret = countDigits(rawValue.slice(0, rawCaret))

    // Ao apagar apenas um separador, remove também o dígito vizinho para o
    // campo não ficar "travado" com a máscara sendo reaplicada.
    if (nextDigits === digits && rawValue.length < masked.length) {
      const removeAt =
        inputType === 'deleteContentForward'
          ? Math.min(digitsBeforeCaret, digits.length - 1)
          : Math.max(0, digitsBeforeCaret - 1)
      nextDigits = digits.slice(0, removeAt) + digits.slice(removeAt + 1)
      digitsBeforeCaret = removeAt
    }

    nextDigits = nextDigits.slice(0, 14)
    onValueChange(nextDigits)

    const nextCaret = caretForDigits(maskCnpj(nextDigits), digitsBeforeCaret)
    requestAnimationFrame(() => {
      inputRef.current?.setSelectionRange(nextCaret, nextCaret)
    })
  }

  return (
    <Input
      {...props}
      ref={inputRef}
      type="text"
      inputMode="numeric"
      autoComplete="off"
      value={masked}
      onChange={handleChange}
    />
  )
}
