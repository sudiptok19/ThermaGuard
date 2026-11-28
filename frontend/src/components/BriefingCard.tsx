// Incident briefing: Claude, else a local open model (Ollama), else a rule-based auto-summary.
// Advisory: it explains the rule engine's evidence and never changes the incident or risk state.
// Only synthetic battery data is sent to any AI; the card always says which source wrote it.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader2, RefreshCw, Sparkles } from 'lucide-react'
import { api, type BriefingResponse } from '@/api/endpoints'
import { ApiError } from '@/api/http'
import { Button } from '@/components/ui/button'
import { Alert, Badge, Card, CardContent, CardHeader, CardTitle } from '@/components/ui/primitives'
import { clock } from '@/lib/format'

const SOURCE_LABEL = {
  claude: 'AI-generated · Claude · advisory',
  local_ai: 'AI-generated · local model · advisory',
  auto: 'Auto-summary · no AI',
} as const

const HEADINGS = new Set([
  'What happened',
  'Why ThermaGuard raised it',
  'Rider response',
  'Recommended next steps',
  'Confidence and limits',
])

function BriefingText({ text }: { text: string }) {
  return (
    <div className="grid gap-1 text-sm leading-relaxed">
      {text.split('\n').map((line, i) => {
        const t = line.trim()
        if (!t) return null
        const heading = t.replace(/[:#*]/g, '').trim()
        if (HEADINGS.has(heading)) {
          return (
            <h4 key={i} className="mt-2 text-xs font-semibold tracking-wide text-muted-foreground uppercase first:mt-0">
              {heading}
            </h4>
          )
        }
        return (
          <p key={i} className={t.startsWith('- ') ? 'pl-3 -indent-3' : undefined}>
            {t.startsWith('- ') ? `• ${t.slice(2)}` : t}
          </p>
        )
      })}
    </div>
  )
}

export function BriefingCard({ incidentId, canGenerate }: { incidentId: string; canGenerate: boolean }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['briefing', incidentId], queryFn: () => api.incidentBriefing(incidentId) })
  const gen = useMutation({
    mutationFn: () => api.generateBriefing(incidentId),
    onSuccess: (data: BriefingResponse) => qc.setQueryData(['briefing', incidentId], data),
  })
  const b = q.data?.briefing
  const configured = q.data?.configured ?? false

  return (
    <Card>
      <CardHeader>
        <div className="flex items-center gap-2">
          <Sparkles className="size-4 text-violet-700" aria-hidden="true" />
          <CardTitle>Incident briefing</CardTitle>
          {b && (
            <Badge variant="outline" className="ml-auto">
              {SOURCE_LABEL[b.source]}
            </Badge>
          )}
        </div>
        <p className="text-xs text-muted-foreground">
          Explains the rule engine&apos;s evidence in plain language. Advisory: it never changes the risk state.
          {q.data?.sources && ` Sources: ${q.data.sources.join(' → ')}.`}
        </p>
      </CardHeader>
      <CardContent className="grid gap-3">
        {gen.error && (
          <Alert variant="destructive">
            {gen.error instanceof ApiError ? gen.error.message : 'Could not generate the briefing.'}
          </Alert>
        )}
        {b ? (
          <>
            <BriefingText text={b.text} />
            <p className="text-[11px] text-muted-foreground">
              {b.model} · {clock(b.created_at)} · requested by {b.created_by} · synthetic data, illustrative thresholds
            </p>
            {b.note && <p className="text-[11px] text-muted-foreground">Fallback used: {b.note}</p>}
          </>
        ) : q.isPending ? null : !configured ? (
          <p className="text-sm text-muted-foreground">
            Not enabled on this server: add <code>ANTHROPIC_API_KEY</code> to <code>.env</code> and restart (see README).
          </p>
        ) : (
          <p className="text-sm text-muted-foreground">No briefing yet for this incident.</p>
        )}
        {canGenerate && configured && (
          <div>
            <Button size="sm" variant={b ? 'outline' : 'default'} onClick={() => gen.mutate()} disabled={gen.isPending}>
              {gen.isPending ? <Loader2 className="animate-spin" /> : b ? <RefreshCw /> : <Sparkles />}
              {gen.isPending ? 'Writing briefing…' : b ? 'Regenerate' : 'Generate briefing'}
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  )
}
