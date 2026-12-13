// Source: https://github.com/fmz200/wool_scripts/blob/HEAD/Scripts/ming.js
let obj = JSON.parse($response.body);
obj.data = [];
$done({body: JSON.stringify(obj)});