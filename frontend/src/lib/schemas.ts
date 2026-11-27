import { z } from 'zod'

// Mirrors the backend policy (backend/auth/security.py); the server stays authoritative.
export const passwordSchema = z
  .object({
    current: z.string().min(1, 'Enter your current password'),
    next: z
      .string()
      .min(12, 'At least 12 characters')
      .max(128, 'At most 128 characters')
      .refine((v) => new Set(v).size >= 5, 'Too repetitive'),
    confirm: z.string(),
  })
  .refine((v) => v.next === v.confirm, { path: ['confirm'], message: 'Passwords do not match' })
  .refine((v) => v.next !== v.current, { path: ['next'], message: 'Choose a new password' })

