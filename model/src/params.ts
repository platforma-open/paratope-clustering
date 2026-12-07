import type { BlockParams } from "@platforma-open/milaboratories.paratope-clustering.kind";
import {
  DEFAULT_COVERAGE_MODE,
  DEFAULT_COVERAGE_THRESHOLD,
  DEFAULT_IDENTITY,
  DEFAULT_PARATOPE_THRESHOLD,
  DEFAULT_SIMILARITY_TYPE,
} from "./dataModel";
import type { BlockData } from "./types";

/**
 * Projects block data onto the kind's params, for exporting the project as a
 * template — the inverse of {@link applyParams}. Every user setting travels;
 * the five view states stay behind.
 */
export function templateParams(data: BlockData): BlockParams {
  return {
    datasetRef: data.datasetRef,
    filterRef: data.filterRef,
    paratopeThreshold: data.paratopeThreshold,
    identity: data.identity,
    similarityType: data.similarityType,
    coverageThreshold: data.coverageThreshold,
    coverageMode: data.coverageMode,
    customBlockLabel: data.customBlockLabel,
    mem: data.mem,
    cpu: data.cpu,
  };
}

/**
 * Puts params onto block data — the inverse of {@link templateParams}.
 *
 * The params describe every user setting, each a whole value, so each is written
 * from them: one the params leave out gets its default (no dataset, no subset, no
 * resource request, an empty label), not the value the data had. The table,
 * alignment and graph states are not in the params and are kept.
 */
export function applyParams(data: BlockData, params: BlockParams): BlockData {
  return {
    ...data,
    datasetRef: params.datasetRef,
    filterRef: params.filterRef,
    paratopeThreshold: params.paratopeThreshold ?? DEFAULT_PARATOPE_THRESHOLD,
    identity: params.identity ?? DEFAULT_IDENTITY,
    similarityType: params.similarityType ?? DEFAULT_SIMILARITY_TYPE,
    coverageThreshold: params.coverageThreshold ?? DEFAULT_COVERAGE_THRESHOLD,
    coverageMode: params.coverageMode ?? DEFAULT_COVERAGE_MODE,
    customBlockLabel: params.customBlockLabel ?? "",
    mem: params.mem,
    cpu: params.cpu,
  };
}
