import { useState } from 'react'
import { exportProjections, type ProjectionExportFormat } from '../../api/projections'

export default function DagExportButtons({
  projectionIds,
  disabled = false,
}: {
  projectionIds: string[]
  disabled?: boolean
}) {
  const [exporting, setExporting] = useState(false)
  const [error, setError] = useState('')

  async function download(format: ProjectionExportFormat) {
    if (projectionIds.length === 0) {
      setError('Select a DAG projection to export.')
      return
    }
    setError('')
    setExporting(true)
    try {
      await exportProjections(projectionIds, format)
    } catch (e) {
      setError(e instanceof Error ? e.message : 'DAG export failed.')
    } finally {
      setExporting(false)
    }
  }

  const buttonClass = 'rounded-full border border-amber-600/50 px-2.5 py-0.5 text-xs font-medium text-amber-300 hover:bg-amber-800/30 disabled:opacity-40'
  return (
    <div className="flex flex-wrap items-center gap-2">
      <button type="button" className={buttonClass} disabled={disabled || exporting} onClick={() => void download('dag_html')}>
        Export DAG HTML
      </button>
      <button type="button" className={buttonClass} disabled={disabled || exporting} onClick={() => void download('dag_mab')}>
        Export MAB Tasks
      </button>
      {exporting && <span role="status" className="text-xs text-slate-400">Exporting…</span>}
      {error && <span role="alert" className="text-xs text-red-300">{error}</span>}
    </div>
  )
}
