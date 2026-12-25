import test from "node:test";
import assert from "node:assert/strict";
import { workspaceSelection, workspaceSearch, formatDecimal, indexCells, ancestorIds, findCells, scenarioInputs, forecastVersion } from "../src/pages/project-details/workspaceModel.js";

test("Workspace routes round-trip and invalid combinations safely default", () => {
  for (const [tab, view] of [["overview",null],["wbs",null],["schedule","recorded"],["schedule","gantt"],["schedule","baseline"],["schedule","network"],["schedule","curve"],["schedule","forecast"],["schedule","variance"],["resources",null],["costs","live"],["costs","budget"],["reports",null]]) {
    assert.deepEqual(workspaceSelection(new URLSearchParams(workspaceSearch(tab,view))), {tab, view});
  }
  assert.deepEqual(workspaceSelection(new URLSearchParams("tab=costs&view=gantt")), {tab:"costs",view:"live"});
  assert.deepEqual(workspaceSelection(new URLSearchParams("tab=invalid&view=budget")), {tab:"overview",view:null});
});
test("Decimal presentation preserves precision, sign and scale without float conversion", () => {
  assert.equal(formatDecimal("87111000000.00"),"87,111,000,000.00");
  assert.equal(formatDecimal("-900719925474099312345678.00100"),"-900,719,925,474,099,312,345,678.00100");
  assert.equal(formatDecimal("0.00"),"0.00");
  assert.equal(formatDecimal(null),"—");
});
const tree = [{id:1,code:"02",name:"فونداسیون",children:[
  {id:2,code:"02.1",name:"تسطیح و تراكم",children:[]},
  {id:3,code:"02.2",name:"دال کف",children:[{id:4,code:"02.2.1",name:"آرماتور‌بندی كف",children:[]}]}
]}, {id:5,code:"03",name:"Walls",children:[]}];
test("Cell index retains hierarchy, display order and expandable IDs", () => {
  const index=indexCells(tree);
  assert.deepEqual(index.rows.map(({task,parentId,depth})=>[task.id,parentId,depth]),[[1,null,0],[2,1,1],[3,1,1],[4,3,2],[5,null,0]]);
  assert.deepEqual([...index.expandable],[1,3]);
  assert.deepEqual(ancestorIds(index,4),[3,1]);
  assert.deepEqual(ancestorIds(index,5),[]);
  assert.deepEqual(ancestorIds(index,999),[]);
});
test("Search finds nested cells by code and normalized Persian or English tokens", () => {
  const index=indexCells(tree);
  const ids=query=>findCells(index,query).map(({task})=>task.id);
  assert.deepEqual(ids("02.2.1"),[4]);
  assert.deepEqual(ids("آرماتور بندی کف"),[4]);
  assert.deepEqual(ids("تراکم"),[2]);
  assert.deepEqual(ids("03 WALLS"),[5]);
  assert.deepEqual(ids(""),[]);
  assert.deepEqual(ids("02 walls"),[]);
});
test("Iterative cell index supports a deep valid WBS without recursive stack growth", () => {
  let root={id:10000,children:[]};
  for(let id=9999;id>=1;id--)root={id,children:[root]};
  const index=indexCells([root]);
  assert.equal(index.rows.length,10000);
  assert.equal(ancestorIds(index,10000).length,9999);
});


test("Forecast draft keeps explicit estimates, never invents missing inputs, and preserves version choice", () => {
  const versions=[{version:2},{version:1}];
  assert.equal(forecastVersion(null,versions),"2");
  assert.equal(forecastVersion("1",versions),"1");
  assert.equal(forecastVersion("",versions),"");
  assert.equal(forecastVersion("3",versions),"2");
  assert.equal(forecastVersion(null,[]),"");
  const edits={"11":{remaining:"6"},"16":{release:"2027-01-17"},"20":{remaining:"",release:""}};
  assert.deepEqual(scenarioInputs(edits),[{task_id:11,remaining_days:6},{task_id:16,not_before:"2027-01-17"}]);
  assert.deepEqual(edits["11"],{remaining:"6"});
});
