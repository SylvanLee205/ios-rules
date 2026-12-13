// Source: https://github.com/fmz200/wool_scripts/blob/HEAD/Scripts/FamilyMart.js
let obj=JSON.parse($response.body);
delete obj.data.topBanner ;
$done({body: JSON.stringify(obj)});
