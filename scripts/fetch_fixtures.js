// Extrae documentos de prueba por _id (consultas indexadas). Las personas se anonimizan.
// Uso: mongosh --quiet <base> scripts/fetch_fixtures.js  (variable global IDS opcional)
const ID = (x) => x;  // los _id de colav.co son texto salvo subjects/events
const pick = {
  works: ["W1949639690", "10.0000/00", "10.1037/xge0000585"],
  person: ["0001497861", "6aefd9055e00d0d45e84c204"],
  affiliations: ["COL0000407", "02d439m40"],
  sources: ["1580-0261", "2799-7898"],
  events: [ObjectId("6afa31384c083dc35a5725ea")],
};
const out = {};
for (const [c, ids] of Object.entries(pick)) out[c] = db.getCollection(c).find({_id: {$in: ids}}).toArray();
out.subjects = db.subjects.find({"descriptions.0": {$exists: true}}).limit(1).toArray();
out.projects = db.projects.find({_id: {$type: "string"}, "groups.0": {$exists: true}, "ranking.0": {$exists: true}}).limit(1).maxTimeMS(20000).toArray()
  .concat(db.projects.find({_id: {$type: "objectId"}}).limit(1).maxTimeMS(20000).toArray());
out.patents = db.patents.find({"applicants.0": {$exists: true}, "abstracts.0": {$exists: true}, "authors.0": {$exists: true}}).limit(1).maxTimeMS(20000).toArray()
  .concat(db.patents.find({"groups.0": {$exists: true}, "ranking.0": {$exists: true}}).limit(1).maxTimeMS(20000).toArray());
// Cobertura de tablas que los documentos anteriores no llenan (primera coincidencia, acotada).
const one = (c, q) => db.getCollection(c).find(q).limit(1).maxTimeMS(30000).toArray();
out.works = out.works.concat(one("works", {"bibliographic_info.minciencias.measured_products.0": {$exists: true}, "rights.0": {$exists: true}}));
out.sources = out.sources.concat(one("sources", {"topics.0": {$exists: true}, "all_topics.0": {$exists: true}, "subjects.0": {$exists: true}}));
out.person = out.person.concat(one("person", {"subjects.0": {$exists: true}}));
let k = 0;
for (const p of out.person) {
  k++;
  p.full_name = "Persona Prueba " + k; p.first_names = ["Persona"]; p.last_names = ["Prueba", String(k)];
  p.initials = "P"; p.aliases = ["persona prueba " + k];
  p.birthdate = -1; p.age = (p.age === null || p.age === undefined) ? null : 99; p.birthplace = {country: "Colombia"};
  for (const e of p.external_ids || []) e.id = (typeof e.id === "object") ? {COD_RH: "000000000" + k} : "SINTETICO-" + k;
}
// El id ciarp de las obras es fila-cédula-marca de tiempo: no entra en los fixtures.
for (const w of out.works) w.external_ids = (w.external_ids || []).filter(e => e.source !== "ciarp");
print(EJSON.stringify(out, {relaxed: false}));
