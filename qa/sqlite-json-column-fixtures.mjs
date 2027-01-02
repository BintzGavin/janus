// Synthetic existing schemas with identical composite IDs across tenants.
// Oracle: chosen values, exact initial bytes, existing unrelated columns.
const project={revision:0,work:{limit:8,enabled:false},label:'café project'}
const facility={revision:0,work:{limit:7,queue:['A','B']},label:'maintenance'}
export const cases=[
 {name:'project',table:'project_config',column:'config_json',keys:{tenant_id:'west',project_id:7},other:{tenant_id:'east',project_id:7},
  schema:`CREATE TABLE project_config(tenant_id TEXT NOT NULL,project_id INTEGER NOT NULL,config_json TEXT NOT NULL CHECK(json_valid(config_json) AND json_extract(config_json,'$.work.limit')<=12),title TEXT NOT NULL,PRIMARY KEY(tenant_id,project_id));`,
  context:'do not rewrite project title',initial:project,chosen:{limit:9,enabled:true},invalid:{limit:15,enabled:true},
  score:'export default s=>({value:s.work.limit})'},
 {name:'facility',table:'facility_jobs',column:'schedule_payload',keys:{account:'west',facility:'F1'},other:{account:'east',facility:'F1'},
  schema:`CREATE TABLE facility_jobs(account TEXT NOT NULL,facility TEXT NOT NULL,schedule_payload TEXT NOT NULL CHECK(json_valid(schedule_payload) AND json_extract(schedule_payload,'$.work.limit')<=12),title TEXT NOT NULL,PRIMARY KEY(account,facility));`,
  context:'retain facility notes',initial:facility,chosen:{limit:10,queue:['B','A','C']},invalid:{limit:15,queue:['C']},
  score:'export default s=>({value:s.work.limit})'}
]
