// Night Glass status: always a dot plus a word, never colour alone.
export type StatusKind = 'working' | 'late' | 'problem' | 'none';

export function Status({ kind, children }: { kind: StatusKind; children: React.ReactNode }) {
  return (
    <span className="status">
      <span className={`dot dot-${kind}`} aria-hidden="true" />
      {children}
    </span>
  );
}
