// Source: https://github.com/fmz200/wool_scripts/blob/HEAD/Scripts/umetrip/umetrip_ads.js
/**
 * 航旅纵横
 */
const version = 'V1.0.1';
const ua = $request.headers.rpid || $request.headers.Rpid;
ua.includes("1000002") || ua.includes("1000019") ? $done({status: "HTTP/1.1 404 Not Found"}) : $done({});
