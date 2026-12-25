import { createContext, useContext } from "react";

// Mirrors backend policy for presentation only. The API is authoritative.
const levels = {
  administrator: {edit:true, approve:true, manage:true, remove:true},
  owner: {edit:true, approve:true, manage:true, remove:true},
  manager: {edit:true, approve:true, manage:true, remove:false},
  member: {edit:true, approve:true, manage:false, remove:false},
  editor: {edit:true, approve:false, manage:false, remove:false},
  viewer: {edit:false, approve:false, manage:false, remove:false},
};
const restricted = levels.viewer;
export const projectPermissions = level => Object.hasOwn(levels, level) ? levels[level] : restricted;
export const ProjectPermissionsContext = createContext(restricted);
export const useProjectPermissions = () => useContext(ProjectPermissionsContext);
