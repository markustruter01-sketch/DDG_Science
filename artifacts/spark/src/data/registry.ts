// The source registry as exported by the pipeline (`watchtower sources-json`).
// CI fails if sources.json is out of step with pipeline/watchtower/sources/registry.yaml.
import raw from './sources.json';

export interface Source {
  id: string;
  name: string;
  provider: string;
  role: string;
  hazards: string[];
  gives: string;
  coverage: string;
  span: string;
  access: string;
  licence_class: string;
  licence_note: string;
  tier: string;
  uses: string[];
  label: string;
  open_checks: string[];
  urls: string[];
  loader_blockers: string[];
}

export const registryVersion: string = raw.registry_date;
export const sources = raw.sources as Source[];
export const cleared = sources.filter((s) => s.loader_blockers.length === 0);
