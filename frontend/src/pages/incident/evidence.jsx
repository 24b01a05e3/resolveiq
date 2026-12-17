import { createContext, useContext } from 'react'
import { EvidenceRef } from '../../components/ui'

// Lets any tab render clickable evidence IDs that open the evidence viewer.
export const EvidenceContext = createContext({ byRef: {}, open: () => {} })

export function Ref({ id }) {
  const { byRef, open } = useContext(EvidenceContext)
  const ev = byRef[id]
  return <EvidenceRef id={id} suspicious={ev?.suspicious} onClick={() => open(id)} />
}

export function Refs({ ids }) {
  if (!ids?.length) return <span className="text-xs text-ink-3">none</span>
  return <span className="inline-flex flex-wrap gap-1">{ids.map((id) => <Ref key={id} id={id} />)}</span>
}
