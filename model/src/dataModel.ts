import { kind } from "@platforma-open/milaboratories.paratope-clustering.kind";
import { createPlDataTableStateV2, DataModelBuilder } from "@platforma-sdk/model";
import type { BlockData, BlockDataV1, LegacyBlockArgs, LegacyUiState } from "./types";

export const blockDataModel = new DataModelBuilder({ kind })
  .from<BlockDataV1>("v1")
  // V1 split the same field set across `args` and `uiState`, so the upgrade
  // flattens the two channels into one and defaults anything a V1 project
  // could have been saved without.
  .upgradeLegacy<LegacyBlockArgs, LegacyUiState>(({ args, uiState }) => ({
    defaultBlockLabel: args?.defaultBlockLabel ?? "",
    customBlockLabel: args?.customBlockLabel ?? "",
    datasetRef: args?.datasetRef,
    paratopeThreshold: args?.paratopeThreshold ?? DEFAULT_PARATOPE_THRESHOLD,
    identity: args?.identity ?? DEFAULT_IDENTITY,
    similarityType: args?.similarityType ?? DEFAULT_SIMILARITY_TYPE,
    coverageThreshold: args?.coverageThreshold ?? DEFAULT_COVERAGE_THRESHOLD,
    coverageMode: args?.coverageMode ?? DEFAULT_COVERAGE_MODE,
    mem: args?.mem,
    cpu: args?.cpu,

    tableState: uiState?.tableState ?? createPlDataTableStateV2(),
    graphStateBubble: uiState?.graphStateBubble ?? defaultGraphStateBubble(),
    alignmentModel: uiState?.alignmentModel ?? {},
    graphStateHistogram: uiState?.graphStateHistogram ?? defaultGraphStateHistogram(),
    graphStateProbDist: uiState?.graphStateProbDist ?? defaultGraphStateProbDist(),
  }))
  // v1 stored a label the UI derived from the clustering parameters; the
  // model now derives it on demand, so the stored copy is dropped.
  .migrate<BlockData>("v2", ({ defaultBlockLabel: _, ...rest }) => rest)
  // Defaults only: the model declares `applyParams`, so a block created with params
  // is `applyParams(defaults, params)` and `init` never sees them.
  .init(() => ({
    customBlockLabel: "",
    datasetRef: undefined,
    filterRef: undefined,
    paratopeThreshold: DEFAULT_PARATOPE_THRESHOLD,
    identity: DEFAULT_IDENTITY,
    similarityType: DEFAULT_SIMILARITY_TYPE,
    coverageThreshold: DEFAULT_COVERAGE_THRESHOLD,
    coverageMode: DEFAULT_COVERAGE_MODE,
    mem: undefined,
    cpu: undefined,

    tableState: createPlDataTableStateV2(),
    graphStateBubble: defaultGraphStateBubble(),
    alignmentModel: {},
    graphStateHistogram: defaultGraphStateHistogram(),
    graphStateProbDist: defaultGraphStateProbDist(),
  }));

export const DEFAULT_PARATOPE_THRESHOLD = 0.5;
export const DEFAULT_IDENTITY = 0.8;
export const DEFAULT_SIMILARITY_TYPE = "blosum62" as const;
export const DEFAULT_COVERAGE_THRESHOLD = 0.9;
export const DEFAULT_COVERAGE_MODE = 0 as const;

// Internals

function defaultGraphStateBubble(): BlockData["graphStateBubble"] {
  return {
    title: "Most abundant clusters",
    template: "bubble",
    currentTab: null,
    layersSettings: {
      bubble: {
        normalizationDirection: null,
      },
    },
  };
}

function defaultGraphStateHistogram(): BlockData["graphStateHistogram"] {
  return {
    title: "Histogram",
    template: "bins",
    currentTab: null,
    layersSettings: {
      bins: { fillColor: "#99e099" },
    },
    axesSettings: {
      axisY: {
        axisLabelsAngle: 90,
        scale: "log",
      },
      other: { binsCount: 30 },
    },
  };
}

function defaultGraphStateProbDist(): BlockData["graphStateProbDist"] {
  return {
    title: "Parapred score distribution",
    template: "line",
    currentTab: null,
    layersSettings: {},
  };
}
