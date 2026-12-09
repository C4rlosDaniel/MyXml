import { apiRequest } from './api.client'

export interface DeviceMachine {
  id: string
  kind?: string | null
  nickname?: string | null
  status?: string | null
  bound_at?: string | null
  last_seen_at?: string | null
}

export interface DeviceStatus {
  required: boolean
  bound: boolean
  has_passkey: boolean
  webauthn_available: boolean
  machine: DeviceMachine | null
}

function b64urlToBuf(value: string): ArrayBuffer {
  const normalized = value.replace(/-/g, '+').replace(/_/g, '/')
  const padded = normalized + '='.repeat((4 - (normalized.length % 4)) % 4)
  const binary = atob(padded)
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i += 1) bytes[i] = binary.charCodeAt(i)
  return bytes.buffer
}

function bufToB64url(buffer: ArrayBuffer): string {
  const bytes = new Uint8Array(buffer)
  let binary = ''
  for (const byte of bytes) binary += String.fromCharCode(byte)
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '')
}

export function webauthnSupported(): boolean {
  return typeof window !== 'undefined' && typeof window.PublicKeyCredential !== 'undefined'
}

function decodeRegistrationOptions(options: Record<string, unknown>): PublicKeyCredentialCreationOptions {
  const exclude = (options.excludeCredentials as Array<Record<string, unknown>> | undefined) ?? []
  return {
    ...(options as unknown as PublicKeyCredentialCreationOptions),
    challenge: b64urlToBuf(String(options.challenge)),
    user: {
      ...(options.user as PublicKeyCredentialUserEntity),
      id: b64urlToBuf(String((options.user as Record<string, unknown>).id)),
    },
    excludeCredentials: exclude.map((item) => ({
      ...(item as unknown as PublicKeyCredentialDescriptor),
      id: b64urlToBuf(String(item.id)),
    })),
  }
}

function decodeAuthenticationOptions(options: Record<string, unknown>): PublicKeyCredentialRequestOptions {
  const allow = (options.allowCredentials as Array<Record<string, unknown>> | undefined) ?? []
  return {
    ...(options as unknown as PublicKeyCredentialRequestOptions),
    challenge: b64urlToBuf(String(options.challenge)),
    allowCredentials: allow.map((item) => ({
      ...(item as unknown as PublicKeyCredentialDescriptor),
      id: b64urlToBuf(String(item.id)),
    })),
  }
}

function serializeCredential(credential: Credential): Record<string, unknown> {
  const publicKey = credential as PublicKeyCredential
  const response = publicKey.response as AuthenticatorAttestationResponse & AuthenticatorAssertionResponse
  const base = {
    id: publicKey.id,
    rawId: bufToB64url(publicKey.rawId),
    type: publicKey.type,
    clientExtensionResults: publicKey.getClientExtensionResults?.() ?? {},
  }
  if ('attestationObject' in response && response.attestationObject) {
    return {
      ...base,
      response: {
        clientDataJSON: bufToB64url(response.clientDataJSON),
        attestationObject: bufToB64url(response.attestationObject),
        transports: response.getTransports?.() ?? [],
      },
    }
  }
  return {
    ...base,
    response: {
      clientDataJSON: bufToB64url(response.clientDataJSON),
      authenticatorData: bufToB64url(response.authenticatorData),
      signature: bufToB64url(response.signature),
      userHandle: response.userHandle ? bufToB64url(response.userHandle) : null,
    },
  }
}

export const deviceService = {
  async status(): Promise<DeviceStatus> {
    return apiRequest<DeviceStatus>('/auth/device/status')
  },

  async bindWithCode(code: string): Promise<DeviceStatus> {
    return apiRequest<DeviceStatus>('/auth/device/bind', {
      method: 'POST',
      body: JSON.stringify({ code }),
    })
  },

  async registerPasskey(): Promise<void> {
    if (!webauthnSupported()) throw new Error('Este navegador não oferece reconhecimento do dispositivo.')
    const options = await apiRequest<Record<string, unknown>>('/auth/device/webauthn/register/options', {
      method: 'POST',
    })
    const publicKey = decodeRegistrationOptions(options)
    const credential = await navigator.credentials.create({ publicKey })
    if (!credential) throw new Error('Não foi possível criar a credencial do dispositivo.')
    await apiRequest('/auth/device/webauthn/register/verify', {
      method: 'POST',
      body: JSON.stringify({ credential: serializeCredential(credential) }),
    })
  },

  async authenticatePasskey(): Promise<DeviceStatus> {
    if (!webauthnSupported()) throw new Error('Este navegador não oferece reconhecimento do dispositivo.')
    const options = await apiRequest<Record<string, unknown>>('/auth/device/webauthn/authenticate/options', {
      method: 'POST',
    })
    const publicKey = decodeAuthenticationOptions(options)
    const credential = await navigator.credentials.get({ publicKey })
    if (!credential) throw new Error('Não foi possível confirmar este dispositivo.')
    return apiRequest<DeviceStatus>('/auth/device/webauthn/authenticate/verify', {
      method: 'POST',
      body: JSON.stringify({ credential: serializeCredential(credential) }),
    })
  },
}
