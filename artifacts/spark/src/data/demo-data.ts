export type SourceStatus = 'Not connected';
export type Source = {
  id: string;
  name: string;
  category: string;
  status: SourceStatus;
  recordsPerDay: number;
  lastSeen: string;
  color: string;
};

export type DemoPoint = {
  id: string;
  sourceId: string;
  label: string;
  kind: 'source' | 'event';
  position: [number, number, number];
};

export const demoSources: Source[] = [
  { id: 'src-warehouse', name: 'Northstar warehouse', category: 'Data warehouse', status: 'Not connected', recordsPerDay: 18420, lastSeen: 'Sample · 2 min ago', color: '#e97950' },
  { id: 'src-events', name: 'Product events', category: 'Event stream', status: 'Not connected', recordsPerDay: 12680, lastSeen: 'Sample · 8 min ago', color: '#75c4a2' },
  { id: 'src-issues', name: 'Issue tracker', category: 'Work management', status: 'Not connected', recordsPerDay: 3920, lastSeen: 'Sample · 23 min ago', color: '#e8bd68' },
  { id: 'src-repo', name: 'Code repository', category: 'Version control', status: 'Not connected', recordsPerDay: 5610, lastSeen: 'Sample · 41 min ago', color: '#78a9d2' },
];

export const demoPoints: DemoPoint[] = [
  { id: 'point-warehouse', sourceId: 'src-warehouse', label: 'Northstar warehouse', kind: 'source', position: [-2.25, .45, .35] },
  { id: 'point-events', sourceId: 'src-events', label: 'Product events', kind: 'source', position: [1.9, 1.2, -.45] },
  { id: 'point-issues', sourceId: 'src-issues', label: 'Issue tracker', kind: 'source', position: [2.45, -1.05, .55] },
  { id: 'point-repo', sourceId: 'src-repo', label: 'Code repository', kind: 'source', position: [-1.3, -1.45, -1.1] },
  { id: 'event-104', sourceId: 'src-events', label: 'session.completed', kind: 'event', position: [1.2, .05, .55] },
  { id: 'event-218', sourceId: 'src-warehouse', label: 'model.refresh', kind: 'event', position: [-1.2, .05, -.45] },
  { id: 'event-332', sourceId: 'src-issues', label: 'issue.updated', kind: 'event', position: [1.25, -.72, -.68] },
  { id: 'event-409', sourceId: 'src-repo', label: 'commit.pushed', kind: 'event', position: [-.65, -1.05, -.1] },
  { id: 'event-517', sourceId: 'src-events', label: 'checkout.started', kind: 'event', position: [1.15, .83, -.12] },
  { id: 'event-611', sourceId: 'src-warehouse', label: 'table.updated', kind: 'event', position: [-1.42, -.52, .7] },
];

export const demoActivity = [
  { id: 'activity-01', sourceId: 'src-events', label: 'session.completed', detail: 'Product events · sample event', time: '2 min ago' },
  { id: 'activity-02', sourceId: 'src-warehouse', label: 'model.refresh', detail: 'Northstar warehouse · sample event', time: '8 min ago' },
  { id: 'activity-03', sourceId: 'src-repo', label: 'commit.pushed', detail: 'Code repository · sample event', time: '17 min ago' },
];
