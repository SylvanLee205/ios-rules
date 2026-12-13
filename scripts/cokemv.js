// Source: https://github.com/ddgksf2013/Scripts/blob/HEAD/cokemv.js
var body = $response.body
    .replace(/<head>/, '<head><link rel="stylesheet" href="https://cdn.jsdelivr.net/gh/ddgksf2013/Html/cokemv.css" type="text/css">');
$done({ body });
