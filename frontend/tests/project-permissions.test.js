import test from "node:test";
import assert from "node:assert/strict";
import { projectPermissions } from "../src/context/projectPermissions.js";

test("Project permissions preserve owner/admin controls and distinguish approval/delegation",()=>{
  assert.deepEqual(projectPermissions("administrator"),{edit:true,approve:true,manage:true,remove:true});
  assert.deepEqual(projectPermissions("owner"),projectPermissions("administrator"));
  assert.deepEqual(projectPermissions("manager"),{edit:true,approve:true,manage:true,remove:false});
  assert.deepEqual(projectPermissions("member"),{edit:true,approve:true,manage:false,remove:false});
  assert.deepEqual(projectPermissions("editor"),{edit:true,approve:false,manage:false,remove:false});
  assert.deepEqual(projectPermissions("viewer"),{edit:false,approve:false,manage:false,remove:false});
  assert.deepEqual(projectPermissions("unknown"),projectPermissions("viewer"));
  assert.deepEqual(projectPermissions(null),projectPermissions("viewer"));
});
