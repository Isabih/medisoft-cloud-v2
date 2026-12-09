// Only use assumeUtc for fields whose API contract explicitly defines UTC.
export function kigaliTime(value:unknown, assumeUtc=false):string {
 if(typeof value!=="string"||!value.trim())return "Unavailable";
 let input=value.trim().replace(" ","T");
 if(!/(Z|[+-]\d{2}:?\d{2})$/i.test(input)){
  if(!assumeUtc)return "Timezone unverified";
  input+="Z";
 }
 const d=new Date(input);
 if(!Number.isFinite(d.getTime()))return "Unavailable";
 return new Intl.DateTimeFormat("en-GB",{timeZone:"Africa/Kigali",day:"2-digit",month:"short",year:"numeric",hour:"2-digit",minute:"2-digit",second:"2-digit",hourCycle:"h23"}).format(d)+" CAT";
}
export function elapsed(seconds:unknown):string{
 if(typeof seconds!=="number"||!Number.isFinite(seconds)||seconds<0)return "Unavailable";
 const s=Math.floor(seconds);
 return Math.floor(s/86400)+"d "+Math.floor(s%86400/3600)+"h "+Math.floor(s%3600/60)+"m "+s%60+"s";
}
