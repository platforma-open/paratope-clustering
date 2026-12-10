import type { BlockParams } from "@platforma-open/milaboratories.paratope-clustering.kind";
import type { PlRef } from "@platforma-sdk/model";
import { describe, expect, test } from "vitest";
import { blockDataModel } from "./dataModel";
import { applyParams, templateParams } from "./params";
import type { BlockData } from "./types";

const defaults = (): BlockData => blockDataModel.getDefaultData().data;

/** Params as the block receives them: they cross a JSON boundary, which drops undefined keys. */
const viaJson = <T>(value: T): T => JSON.parse(JSON.stringify(value)) as T;

const datasetRef: PlRef = { __isRef: true, blockId: "upstreamClonotyping", name: "abundance" };
const filterRef: PlRef = { __isRef: true, blockId: "upstreamLabeling", name: "subset" };

/** Every setting changed from its default, and view state the user arranged. */
function filled(): BlockData {
  return {
    ...defaults(),
    customBlockLabel: "Heavy chain paratopes",
    datasetRef,
    filterRef,
    paratopeThreshold: 0.7,
    identity: 0.95,
    similarityType: "sequence-identity",
    coverageThreshold: 0.6,
    coverageMode: 2,
    mem: 32,
    cpu: 8,

    tableState: {
      version: 9,
      stateCache: [
        {
          sourceId: "clusters",
          gridState: {},
          sorting: [],
          hiddenColIds: [],
          sheetsState: [],
          filtersState: null,
          defaultFiltersState: null,
          searchString: "CARDY",
        },
      ],
      pTableParams: {
        sourceId: "clusters",
        hiddenColIds: null,
        sorting: null,
        filters: null,
        defaultFilters: null,
      },
    },
    graphStateBubble: { ...defaults().graphStateBubble, title: "Top clusters" },
    alignmentModel: { version: 1 },
    graphStateHistogram: { ...defaults().graphStateHistogram, currentTab: "axes" },
    graphStateProbDist: { ...defaults().graphStateProbDist, title: "Scores" },
  };
}

/** Params a template exported from another configured block would carry. */
const fullParams: BlockParams = {
  datasetRef: { __isRef: true, blockId: "otherClonotyping", name: "abundance" },
  paratopeThreshold: 0.3,
  identity: 0.5,
  similarityType: "blosum80",
  coverageThreshold: 0.75,
  coverageMode: 1,
  customBlockLabel: "Light chain",
  mem: 16,
  cpu: 4,
};

const paramsCases: [string, BlockParams][] = [
  ["empty params", {}],
  ["partial params", { datasetRef, identity: 0.9 }],
  ["full params", fullParams],
  ["params of the filled data", templateParams(filled())],
];

const dataCases: [string, () => BlockData][] = [
  ["defaults", defaults],
  ["filled data", filled],
];

describe("templateParams(applyParams(d, p)) does not depend on d", () => {
  for (const [paramsName, params] of paramsCases) {
    for (const [dataName, data] of dataCases) {
      test(`${paramsName} on ${dataName}`, () => {
        const p = viaJson(params);
        expect(viaJson(templateParams(applyParams(data(), p)))).toEqual(
          viaJson(templateParams(applyParams(defaults(), p))),
        );
      });
    }
  }
});

describe("applyParams(d, templateParams(d)) gives d back", () => {
  for (const [dataName, data] of dataCases) {
    test(dataName, () => {
      const d = data();
      expect(applyParams(d, viaJson(templateParams(d)))).toEqual(d);
    });
  }
});

describe("applyParams", () => {
  test("writes every setting the params carry and keeps the view state", () => {
    const d = filled();
    const result = applyParams(d, viaJson(fullParams));

    expect(templateParams(result)).toEqual(fullParams);
    expect(result.tableState).toEqual(d.tableState);
    expect(result.graphStateBubble).toEqual(d.graphStateBubble);
    expect(result.alignmentModel).toEqual(d.alignmentModel);
    expect(result.graphStateHistogram).toEqual(d.graphStateHistogram);
    expect(result.graphStateProbDist).toEqual(d.graphStateProbDist);
  });

  test("resets a setting the params leave out to its default", () => {
    const d = filled();
    const result = applyParams(d, viaJson({ datasetRef }));

    expect(templateParams(result)).toEqual(templateParams({ ...defaults(), datasetRef }));
    expect(result.filterRef).toBeUndefined();
    expect(result.mem).toBeUndefined();
    expect(result.cpu).toBeUndefined();
    expect(result.graphStateBubble).toEqual(d.graphStateBubble);
  });

  // What `init(params)` produced before the model declared `applyParams`: the params' value
  // where they give one, the default otherwise, and default view state.
  test("on the defaults gives what creating the block with the params used to", () => {
    const params = viaJson({ ...fullParams, filterRef });
    expect(applyParams(defaults(), params)).toEqual({
      customBlockLabel: "Light chain",
      datasetRef: fullParams.datasetRef,
      filterRef,
      paratopeThreshold: 0.3,
      identity: 0.5,
      similarityType: "blosum80",
      coverageThreshold: 0.75,
      coverageMode: 1,
      mem: 16,
      cpu: 4,

      tableState: defaults().tableState,
      graphStateBubble: defaults().graphStateBubble,
      alignmentModel: {},
      graphStateHistogram: defaults().graphStateHistogram,
      graphStateProbDist: defaults().graphStateProbDist,
    });

    expect(applyParams(defaults(), viaJson({ identity: 0.6 }))).toEqual({
      ...defaults(),
      identity: 0.6,
    });
  });
});
