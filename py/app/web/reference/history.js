/** Small, owner-scoped navigation bookmark; never stores photos or credentials. */
export class ReferenceHistory {
  configure(userId){this.key=`cammate.references.${userId}`;}
  current(){try{return JSON.parse(localStorage.getItem(this.key)||'null');}catch{return null;}}
  save(id,scroll=0){if(this.key)localStorage.setItem(this.key,JSON.stringify({id,scroll}));}
}
