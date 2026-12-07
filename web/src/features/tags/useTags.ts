import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { tagsService, type ApplyTagsPayload, type ApplyTagsResult, type Tag, type TagJob, type TagStatus } from '@/services/tags.service'

export const tagKeys = {
  all: ['tags'] as const,
  list: (companyId: string, search = '', status = 'ativa') =>
    ['tags', 'list', companyId, search, status] as const,
  job: (jobId: string) => ['tags', 'job', jobId] as const,
}

export function useTagsQuery(companyId: string | null | undefined, search = '', status = 'ativa', enabled = true) {
  return useQuery<Tag[]>({
    queryKey: tagKeys.list(companyId ?? '', search, status),
    queryFn: () => tagsService.list(companyId ?? '', { search, status }),
    enabled: Boolean(companyId) && enabled,
    staleTime: 60_000,
  })
}

export function useTagCrud(companyId: string | undefined) {
  const client = useQueryClient()
  const invalidar = () => client.invalidateQueries({ queryKey: tagKeys.all })
  return {
    criar: useMutation({
      mutationFn: ({ name, color }: { name: string; color: string | null }) =>
        tagsService.create(companyId ?? '', name, color),
      onSuccess: invalidar,
    }),
    atualizar: useMutation({
      mutationFn: ({ id, name, color }: { id: string; name: string; color: string | null }) =>
        tagsService.update(id, { name, color }),
      onSuccess: invalidar,
    }),
    alterarStatus: useMutation({
      mutationFn: ({ id, status }: { id: string; status: TagStatus }) => tagsService.setStatus(id, status),
      onSuccess: invalidar,
    }),
    excluir: useMutation({
      mutationFn: (id: string) => tagsService.remove(id),
      onSuccess: invalidar,
    }),
  }
}

/** Acompanha job de lote grande (polling enquanto não termina). */
export function useTagJob(jobId: string | null) {
  return useQuery<TagJob | null>({
    queryKey: tagKeys.job(jobId ?? ''),
    queryFn: () => (jobId ? tagsService.getJob(jobId) : null),
    enabled: Boolean(jobId),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status === 'queued' || status === 'running' ? 1200 : false
    },
  })
}

export function useApplyTags(
  mutationFn: (payload: ApplyTagsPayload) => Promise<ApplyTagsResult>,
) {
  const client = useQueryClient()
  return useMutation<ApplyTagsResult, Error, ApplyTagsPayload>({
    mutationFn,
    onSuccess: () => client.invalidateQueries({ queryKey: tagKeys.all }),
  })
}
