import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ActivityIndicator, Alert, Keyboard, KeyboardAvoidingView, Platform, Pressable, SafeAreaView, ScrollView, StatusBar, StyleSheet, Text, TextInput, View } from "react-native";
import * as Location from "expo-location";
import * as Speech from "expo-speech";
import AsyncStorage from "@react-native-async-storage/async-storage";
import { WebView } from "react-native-webview";

const API = process.env.EXPO_PUBLIC_API_URL || "http://localhost:8000";
const GEOCODER = "https://photon.komoot.io/api/";
const ROUTE_CACHE_KEY = "urbanflow.navigate.last-route.v1";
type Point = { latitude: number; longitude: number };
type Place = { label: string; detail: string; point: Point };
type Segment = { segment_id: string; name: string; area: string | null; latitude: number; longitude: number; geometry: [number, number][] | null; geometry_source: string; speed_source: string; speed_kph: number; incidents: { title: string; type: string; severity: string; status: string }[] };
type Maneuver = { type: string; instruction: string; turn_angle_degrees: number; from_segment_id: string; to_segment_id: string; junction: Point; distance_from_route_start_km: number; geometry_gap_m: number };
type Route = { maneuvers: Maneuver[]; rank: number; estimated_minutes: number; distance_km: number; segment_count: number; measured_speed_segments: number; fallback_speed_segments: number; data_quality: string; segments: Segment[]; warnings: string[] };
type Plan = { generated_at: string; routes: Route[]; limitations: string[] };
type CachedTrip = { plan: Plan; origin: Point; destination: Point; savedAt: string };

const MAP_HTML = (route: Route | null, origin: Point | null, destination: Point | null) => {
  const points = route?.segments.flatMap(s => s.geometry?.length ? s.geometry : [[s.latitude, s.longitude]]) ?? [];
  const start = origin ? [origin.latitude, origin.longitude] : [6.5244,3.3792];
  const end = destination ? [destination.latitude,destination.longitude] : null;
  const routeJson = JSON.stringify(points);
  return `<!doctype html><html><head><meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no"><link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"><style>*{box-sizing:border-box}html,body,#map{height:100%;width:100%;margin:0;background:#eaf0ee}.leaflet-control-attribution{font-size:8px!important}</style></head><body><div id="map"></div><script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script><script>
const map=L.map('map',{zoomControl:false}).setView([6.5244,3.3792],12);L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:19,attribution:'© OpenStreetMap'}).addTo(map);
const pts=${routeJson}; const start=${JSON.stringify(start)}; const end=${JSON.stringify(end)};
if(pts.length){const line=L.polyline(pts,{color:'#128568',weight:6,opacity:.9}).addTo(map);pts.forEach((p,i)=>L.circleMarker(p,{radius:i===0||i===pts.length-1?7:4,color:'#fff',weight:2,fillColor:'#128568',fillOpacity:1}).addTo(map).bindPopup('Road section '+(i+1)));const bounds=line.getBounds();if(start)bounds.extend(start);if(end)bounds.extend(end);map.fitBounds(bounds,{padding:[30,30]});}
if(start)L.circleMarker(start,{radius:8,color:'#fff',weight:2,fillColor:'#2376d2',fillOpacity:1}).addTo(map).bindPopup('Starting point');
if(end)L.circleMarker(end,{radius:8,color:'#fff',weight:2,fillColor:'#d35c4c',fillOpacity:1}).addTo(map).bindPopup('Destination');
let liveMarker=null;window.updateCurrentLocation=(lat,lon)=>{if(liveMarker)map.removeLayer(liveMarker);liveMarker=L.circleMarker([lat,lon],{radius:9,color:'#fff',weight:3,fillColor:'#2368d1',fillOpacity:1}).addTo(map).bindPopup('Your current location');};
</script></body></html>`;
};

async function searchPlaces(query: string): Promise<Place[]> {
  const params = new URLSearchParams({ q: query, lat: "6.5244", lon: "3.3792", limit: "5", lang: "en" });
  const response = await fetch(`${GEOCODER}?${params}`, { headers: { Accept: "application/geo+json" } });
  if (!response.ok) throw new Error("Place search is temporarily unavailable.");
  const data = await response.json();
  return (data.features || []).map((feature: any) => {
    const p = feature.properties || {}; const [longitude, latitude] = feature.geometry.coordinates;
    return { label: [p.name,p.street,p.city||p.district||p.county,p.state].filter((v,i,a)=>v&&a.indexOf(v)===i).join(", ") || "Unnamed place", detail: [p.type,p.country].filter(Boolean).join(" · "), point: { latitude, longitude } };
  }).filter((place: Place) => Number.isFinite(place.point.latitude) && Number.isFinite(place.point.longitude));
}

function PlaceField({ title, value, onChange, onSelect, placeholder }: { title:string; value:string; onChange:(v:string)=>void; onSelect:(p:Place)=>void; placeholder:string }) {
  const [items,setItems]=useState<Place[]>([]); const [loading,setLoading]=useState(false);
  useEffect(()=>{ if(value.trim().length<3 || /^-?\d+(\.\d+)?\s*,\s*-?\d+(\.\d+)?$/.test(value.trim())){setItems([]);return;}
    const controller=new AbortController(); const timer=setTimeout(async()=>{setLoading(true);try{const found=await searchPlaces(value.trim());if(!controller.signal.aborted)setItems(found);}catch{if(!controller.signal.aborted)setItems([]);}finally{if(!controller.signal.aborted)setLoading(false);}},450);
    return ()=>{clearTimeout(timer);controller.abort();};
  },[value]);
  return <View style={styles.fieldWrap}><Text style={styles.fieldLabel}>{title}</Text><View style={styles.inputRow}><TextInput style={styles.input} value={value} onChangeText={onChange} placeholder={placeholder} placeholderTextColor="#9aa7b2" autoCorrect={false}/>{loading&&<ActivityIndicator size="small" color="#128568"/>}</View>
    {items.length>0&&<View style={styles.suggestions}>{items.map((item,index)=><Pressable key={item.label+index} style={styles.suggestion} onPress={()=>{onSelect(item);Keyboard.dismiss();setItems([]);}}><Text style={styles.suggestionTitle}>{item.label}</Text><Text style={styles.suggestionDetail}>{item.detail}</Text></Pressable>)}</View>}
  </View>;
}
function coordinate(value:string):Point|null {const p=value.split(",").map(x=>Number(x.trim()));if(p.length!==2||!p.every(Number.isFinite)||Math.abs(p[0])>90||Math.abs(p[1])>180)return null;return{latitude:p[0],longitude:p[1]};}

export default function App() {
  const [originText,setOriginText]=useState(""); const [destinationText,setDestinationText]=useState("");
  const [origin,setOrigin]=useState<Point|null>(null); const [destination,setDestination]=useState<Point|null>(null);
  const [plan,setPlan]=useState<Plan|null>(null); const [selected,setSelected]=useState(0); const [cachedAt,setCachedAt]=useState(""); const [cacheReady,setCacheReady]=useState(false); const [usingCachedRoute,setUsingCachedRoute]=useState(false);
  const [busy,setBusy]=useState(false); const [refreshing,setRefreshing]=useState(false); const [error,setError]=useState("");
  const [notice,setNotice]=useState(""); const [autoRefresh,setAutoRefresh]=useState(true); const [updated,setUpdated]=useState("");
  const [currentPosition,setCurrentPosition]=useState<Point|null>(null); const [navigating,setNavigating]=useState(false); const [offRoute,setOffRoute]=useState(false); const [navigationMessage,setNavigationMessage]=useState("");
  const locationWatch=React.useRef<Location.LocationSubscription|null>(null); const offRouteSamples=React.useRef(0); const mapRef=React.useRef<WebView>(null); const announcedOffRoute=React.useRef(false);
  useEffect(()=>{let active=true;AsyncStorage.getItem(ROUTE_CACHE_KEY).then(raw=>{if(!active||!raw)return;try{const saved=JSON.parse(raw) as CachedTrip;if(saved.plan?.routes?.length&&saved.origin&&saved.destination){setPlan(saved.plan);setOrigin(saved.origin);setDestination(saved.destination);setOriginText(`${saved.origin.latitude.toFixed(6)}, ${saved.origin.longitude.toFixed(6)}`);setDestinationText(`${saved.destination.latitude.toFixed(6)}, ${saved.destination.longitude.toFixed(6)}`);setUpdated(new Date(saved.plan.generated_at).toLocaleString());setCachedAt(saved.savedAt);setUsingCachedRoute(true);setNotice("Showing your last saved route. Refresh when you have an internet connection to check current conditions.");}}catch{void AsyncStorage.removeItem(ROUTE_CACHE_KEY);}}).catch(()=>{}).finally(()=>{if(active)setCacheReady(true);});return()=>{active=false;};},[]);
  const route=plan?.routes[selected]??null;
  const routeRef=React.useRef<Route|null>(route);
  const mapHtml=useMemo(()=>MAP_HTML(route,origin,destination),[route,origin,destination]);
  useEffect(()=>{routeRef.current=route;},[route]);
  useEffect(()=>{if(currentPosition){mapRef.current?.injectJavaScript("window.updateCurrentLocation && window.updateCurrentLocation("+currentPosition.latitude+","+currentPosition.longitude+");true;");}},[currentPosition]);
  const chooseOrigin=(place:Place)=>{setOriginText(place.label);setOrigin(place.point);};
  const chooseDestination=(place:Place)=>{setDestinationText(place.label);setDestination(place.point);};
  const currentOrigin=()=>coordinate(originText)||origin;
  const currentDestination=()=>coordinate(destinationText)||destination;
  const findRoute=useCallback(async(silent=false)=>{
    const from=currentOrigin();const to=currentDestination();
    if(!from||!to){if(!silent)setError("Choose both places from the suggestions or enter coordinates as latitude, longitude.");return;}
    if(silent)setRefreshing(true);else{setBusy(true);setError("");}
    try{
      const params=new URLSearchParams({origin_latitude:String(from.latitude),origin_longitude:String(from.longitude),destination_latitude:String(to.latitude),destination_longitude:String(to.longitude),alternatives:"3"});
      const response=await fetch(`${API}/api/v1/routes/plan?${params}`);const body=await response.json();
      if(!response.ok)throw new Error(body.detail||`Route request failed (${response.status})`);
      const next=body as Plan;const previous=plan?.routes[selected];const key=previous?.segments.map(s=>s.segment_id).join("|");
      const nextIndex=key?next.routes.findIndex(r=>r.segments.map(s=>s.segment_id).join("|")===key):0;
      const index=nextIndex>=0?nextIndex:0;const chosen=next.routes[index];
      if(silent&&previous&&chosen){const changed=key!==chosen.segments.map(s=>s.segment_id).join("|");const delta=chosen.estimated_minutes-previous.estimated_minutes;
        setNotice(changed?"The recommended route changed. Review the updated route before travelling.":delta? `Journey estimate changed by ${delta>0?"+":""}${delta} minute(s).`:"Route checked. No change to your selected route or estimate.");
      }else if(!silent)setNotice("");
      setPlan(next);setSelected(index);setUpdated(new Date().toLocaleTimeString());setUsingCachedRoute(false);
      const savedAt=new Date().toISOString();setCachedAt(savedAt);
      void AsyncStorage.setItem(ROUTE_CACHE_KEY,JSON.stringify({plan:next,origin:from,destination:to,savedAt} satisfies CachedTrip)).catch(()=>setNotice("Route calculated, but this device could not save an offline copy."));
    }catch(e){if(!silent){setError(e instanceof Error?e.message:"Unable to calculate a route.");setNotice(plan?"Unable to reach UrbanFlow. Your last route remains available; its conditions may be out of date.":"Unable to reach UrbanFlow. Check your connection and try again.");}else setNotice("Could not refresh routes. The previous route remains visible; its conditions may be out of date.");}
    finally{setBusy(false);setRefreshing(false);}
  },[originText,destinationText,origin,destination,plan,selected]);
  useEffect(()=>{if(!autoRefresh||!plan)return;const timer=setInterval(()=>void findRoute(true),60000);return()=>clearInterval(timer);},[autoRefresh,plan,findRoute]);
  const distanceToRouteKm=(point:Point, selectedRoute:Route):number=>{
    const pts=selectedRoute.segments.flatMap(x=>x.geometry?.length?x.geometry.map(([latitude,longitude])=>({latitude,longitude})): [{latitude:x.latitude,longitude:x.longitude}]);
    if(pts.length===0)return Number.POSITIVE_INFINITY;
    const lat0=point.latitude*Math.PI/180;const sx=111.32*Math.cos(lat0);const sy=110.574;
    const px=point.longitude*sx,py=point.latitude*sy;let best=Number.POSITIVE_INFINITY;
    const pairs=pts.length===1?[[pts[0],pts[0]] as const]:pts.slice(0,-1).map((p,i)=>[p,pts[i+1]] as const);
    for(const [a,b] of pairs){const ax=a.longitude*sx,ay=a.latitude*sy,bx=b.longitude*sx,by=b.latitude*sy,dx=bx-ax,dy=by-ay;
      const d=dx*dx+dy*dy;const t=d?Math.max(0,Math.min(1,((px-ax)*dx+(py-ay)*dy)/d)):0;
      best=Math.min(best,Math.hypot(px-(ax+t*dx),py-(ay+t*dy)));}
    return best;
  };
  const stopNavigation=()=>{locationWatch.current?.remove();locationWatch.current=null;setNavigating(false);setOffRoute(false);announcedOffRoute.current=false;offRouteSamples.current=0;setNavigationMessage("Location tracking stopped.");Speech.stop();};
  const startNavigation=async()=>{
    if(!route||!destination){setError("Calculate a route and set a destination before starting navigation.");return;}
    setError("");try{const permission=await Location.requestForegroundPermissionsAsync();
      if(!permission.granted){setError("Location permission is required for live navigation. The planned route remains available.");return;}
      const initial=await Location.getCurrentPositionAsync({accuracy:Location.Accuracy.High});
      const point={latitude:initial.coords.latitude,longitude:initial.coords.longitude};setCurrentPosition(point);setOrigin(point);setOriginText(point.latitude.toFixed(6)+", "+point.longitude.toFixed(6));
      locationWatch.current?.remove();
      const subscription=await Location.watchPositionAsync({accuracy:Location.Accuracy.High,timeInterval:5000,distanceInterval:15},position=>{
        const next={latitude:position.coords.latitude,longitude:position.coords.longitude};setCurrentPosition(next);
        const activeRoute=routeRef.current;if(!activeRoute)return;const distance=distanceToRouteKm(next,activeRoute);
        if(distance>0.25){offRouteSamples.current+=1;}else{offRouteSamples.current=0;if(announcedOffRoute.current){announcedOffRoute.current=false;setOffRoute(false);setNavigationMessage("Your GPS position is near the mapped route reference points again.");}}
        if(offRouteSamples.current>=3&&!announcedOffRoute.current){announcedOffRoute.current=true;setOffRoute(true);setNavigationMessage("GPS is more than 250 metres from the mapped route reference points. Check your position and consider recalculating.");Speech.speak("You may be away from the planned route. Please check your route.");}
      });
      locationWatch.current=subscription;setNavigating(true);setNavigationMessage("GPS tracking is active. Follow the mapped route and road signs.");
      Speech.speak("Navigation tracking started. Follow the mapped route and road signs.");
    }catch(e){setError(e instanceof Error?e.message:"Unable to start location tracking.");}
  };
  const recalculateFromCurrent=()=>{if(!currentPosition){setError("Waiting for a GPS position.");return;}setOrigin(currentPosition);setOriginText(currentPosition.latitude.toFixed(6)+", "+currentPosition.longitude.toFixed(6));setOffRoute(false);announcedOffRoute.current=false;offRouteSamples.current=0;setNotice("Origin updated. Tap Find routes to recalculate from your current location.");};
  useEffect(()=>()=>{locationWatch.current?.remove();Speech.stop();},[]);
  const useMyLocation=async()=>{setError("");try{const permission=await Location.requestForegroundPermissionsAsync();if(!permission.granted){setError("Location permission was not granted. You can search for your starting point instead.");return;}
    const pos=await Location.getCurrentPositionAsync({accuracy:Location.Accuracy.Balanced});const point={latitude:pos.coords.latitude,longitude:pos.coords.longitude};setOrigin(point);setOriginText(`${point.latitude.toFixed(6)}, ${point.longitude.toFixed(6)}`);
  }catch{setError("Unable to get your location. Check device location settings or search for a place.");}};
  return <SafeAreaView style={styles.safe}><StatusBar barStyle="dark-content" backgroundColor="#f4f7f8"/><KeyboardAvoidingView style={styles.container} behavior={Platform.OS==="ios"?"padding":undefined}>
    <View style={styles.header}><View style={styles.logo}><Text style={styles.logoText}>U</Text></View><View style={{flex:1}}><Text style={styles.brand}>UrbanFlow</Text><Text style={styles.brandSub}>NAVIGATE · LAGOS</Text></View><View style={styles.pilot}><View style={styles.pilotDot}/><Text style={styles.pilotText}>PILOT</Text></View></View>
    <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={styles.content}>
      <Text style={styles.eyebrow}>YOUR CITY. YOUR JOURNEY.</Text><Text style={styles.heading}>Where to?</Text><Text style={styles.subtitle}>Find available routes across the UrbanFlow road network.</Text>
      <View style={styles.card}>
        <PlaceField title="FROM" value={originText} onChange={v=>{setOriginText(v);setOrigin(null);}} onSelect={chooseOrigin} placeholder="Search a place or enter coordinates"/>
        <Pressable style={styles.locationButton} onPress={useMyLocation}><Text style={styles.locationIcon}>◎</Text><Text style={styles.locationText}>Use my current location</Text></Pressable>
        <PlaceField title="TO" value={destinationText} onChange={v=>{setDestinationText(v);setDestination(null);}} onSelect={chooseDestination} placeholder="Where are you going?"/>
        <Pressable style={[styles.primaryButton,busy&&styles.disabled]} disabled={busy} onPress={()=>void findRoute(false)}><Text style={styles.primaryText}>{busy?"Finding routes…":"Find routes  →"}</Text></Pressable>
        <Text style={styles.privacy}>Your device location is requested only when you tap the location button. Place searches are sent to Photon / OpenStreetMap.</Text>
      </View>
      {!cacheReady&&<Text style={styles.muted}>Checking saved routes…</Text>}
      {usingCachedRoute&&<View style={styles.offlineBanner}><Text style={styles.offlineTitle}>SAVED ROUTE · NOT LIVE</Text><Text style={styles.offlineText}>Last saved {cachedAt?new Date(cachedAt).toLocaleString():"on this device"}. Route estimates and incident information may be outdated. Map tiles and place search still need internet access.</Text></View>}
      {error!==""&&<View style={styles.error}><Text style={styles.errorText}>{error}</Text></View>}
      {plan&&<View style={styles.card}>
        <View style={styles.resultsHeader}><View><Text style={styles.sectionTitle}>Available routes</Text><Text style={styles.muted}>Updated {updated}</Text></View><Pressable onPress={()=>void findRoute(true)}><Text style={styles.refresh}>{refreshing?"Updating…":"↻ Refresh"}</Text></Pressable></View>
        <View style={styles.navigationControls}>{!navigating?<Pressable style={styles.startNavButton} onPress={()=>void startNavigation()}><Text style={styles.primaryText}>Start live navigation</Text></Pressable>:<Pressable style={styles.stopNavButton} onPress={stopNavigation}><Text style={styles.stopNavText}>Stop navigation</Text></Pressable>}{navigating&&<Text style={styles.liveStatus}>● GPS tracking active</Text>}{!!navigationMessage&&<Text style={[styles.navigationMessage,offRoute&&styles.warning]}>{navigationMessage}</Text>}{offRoute&&<Pressable style={styles.recalculateButton} onPress={recalculateFromCurrent}><Text style={styles.recalculateText}>Update origin from my location</Text></Pressable>}</View>
        <Pressable style={styles.toggleRow} onPress={()=>setAutoRefresh(v=>!v)}><View style={[styles.toggle,autoRefresh&&styles.toggleOn]}><View style={[styles.toggleKnob,autoRefresh&&styles.knobOn]}/></View><Text style={styles.toggleText}>Refresh routes every minute</Text></Pressable>
        {!!notice&&<Text style={styles.notice}>{notice}</Text>}
        {plan.routes.map((item,index)=><Pressable key={item.rank} onPress={()=>setSelected(index)} style={[styles.routeOption,index===selected&&styles.routeSelected]}>
          <View style={styles.routeTop}><Text style={styles.routeName}>{index===0?"FASTEST AVAILABLE":`ALTERNATIVE ${index}`}</Text><Text style={styles.eta}>{item.estimated_minutes} min</Text></View>
          <Text style={styles.routeMeta}>{item.distance_km} km · {item.segment_count} road sections</Text>
          <Text style={styles.routeQuality}>{item.measured_speed_segments} measured · {item.fallback_speed_segments} calibrated estimates</Text>
        </Pressable>)}
        {route&&<View style={styles.conditions}><Text style={styles.sectionTitle}>Route conditions</Text>{route.warnings.length?route.warnings.map((w,i)=><Text style={styles.warning} key={i}>⚠ {w}</Text>):<Text style={styles.good}>No active incident warnings linked to these road sections.</Text>}
          {route.maneuvers?.length>0&&<View style={styles.maneuvers}><Text style={styles.sectionTitle}>Geometry-backed junction guidance</Text>{route.maneuvers.map((m,i)=><View style={styles.maneuver} key={`${m.from_segment_id}-${m.to_segment_id}-${i}`}><Text style={styles.maneuverInstruction}>↗ {m.instruction}</Text><Text style={styles.segmentMeta}>{m.distance_from_route_start_km} km from route start · {m.geometry_gap_m} m centreline gap</Text></View>)}</View>}{route.segments.map(s=><View style={styles.segment} key={s.segment_id}><Text style={styles.segmentName}>{s.name}{s.area?` · ${s.area}`:""}</Text><Text style={styles.segmentMeta}>{s.speed_kph} km/h · {s.speed_source==="measured"?"measured":"calibrated estimate"}</Text></View>)}
        </View>}
      </View>}
      <View style={styles.mapCard}><View style={styles.mapHeading}><Text style={styles.sectionTitle}>Route map</Text><Text style={styles.mapTag}>LAGOS, NIGERIA</Text></View><WebView ref={mapRef} key={mapHtml} originWhitelist={["*"]} source={{html:mapHtml}} onLoad={()=>{if(currentPosition)mapRef.current?.injectJavaScript("window.updateCurrentLocation && window.updateCurrentLocation("+currentPosition.latitude+","+currentPosition.longitude+");true;");}} javaScriptEnabled domStorageEnabled style={styles.map}/></View>
      <View style={styles.disclaimer}><Text style={styles.disclaimerTitle}>Pilot service · estimates may be incomplete</Text><Text style={styles.disclaimerText}>Routes depend on the configured road graph. Missing measured speeds may use configured reference speeds. Incident reports are warnings, not verified conditions. GPS tracking is foreground-only. Off-route checks use operator-supplied road centerlines where available; sections without geometry fall back to representative points and remain approximate. This version does not yet provide turn-by-turn instructions or a guaranteed live ETA.</Text></View>
    </ScrollView>
    <View style={styles.bottom}><Text style={styles.bottomText}>URBANFLOW · SMARTER MOVEMENT FOR LAGOS</Text></View>
  </KeyboardAvoidingView></SafeAreaView>;
}

const styles=StyleSheet.create({
 safe:{flex:1,backgroundColor:"#f4f7f8"},container:{flex:1},header:{height:66,backgroundColor:"#fff",borderBottomWidth:1,borderBottomColor:"#e7ecee",paddingHorizontal:20,flexDirection:"row",alignItems:"center",gap:11},
 logo:{width:37,height:37,borderRadius:11,backgroundColor:"#128568",alignItems:"center",justifyContent:"center"},logoText:{color:"#fff",fontWeight:"900",fontSize:21},brand:{fontSize:17,fontWeight:"800",color:"#1b2d3b"},brandSub:{fontSize:8,letterSpacing:1.6,color:"#8997a2",marginTop:2},pilot:{flexDirection:"row",alignItems:"center",gap:6,backgroundColor:"#eef8f3",paddingHorizontal:10,paddingVertical:6,borderRadius:20},pilotDot:{width:6,height:6,borderRadius:3,backgroundColor:"#128568"},pilotText:{fontSize:8,fontWeight:"800",color:"#128568",letterSpacing:1},
 content:{padding:18,paddingBottom:28},eyebrow:{fontSize:9,letterSpacing:1.7,color:"#128568",fontWeight:"800",marginTop:12},heading:{fontSize:30,fontWeight:"900",letterSpacing:-.8,color:"#172b3a",marginTop:7},subtitle:{fontSize:12,lineHeight:19,color:"#778794",marginTop:5,marginBottom:18},
 card:{backgroundColor:"#fff",borderRadius:14,borderWidth:1,borderColor:"#e7edef",padding:16,marginBottom:14},fieldWrap:{position:"relative",zIndex:3},fieldLabel:{fontSize:9,letterSpacing:1.1,fontWeight:"800",color:"#617382",marginBottom:8},inputRow:{minHeight:46,borderWidth:1,borderColor:"#e0e7e9",borderRadius:8,paddingHorizontal:11,flexDirection:"row",alignItems:"center"},input:{flex:1,fontSize:12,color:"#24394a",paddingVertical:10},suggestions:{position:"relative",backgroundColor:"#fff",borderWidth:1,borderColor:"#e2e9eb",borderRadius:8,marginTop:4,overflow:"hidden"},suggestion:{padding:11,borderBottomWidth:1,borderBottomColor:"#f0f2f3"},suggestionTitle:{fontSize:11,color:"#33495a",fontWeight:"700"},suggestionDetail:{fontSize:9,color:"#8a98a3",marginTop:3},
 locationButton:{flexDirection:"row",alignItems:"center",gap:7,paddingVertical:13},locationIcon:{fontSize:17,color:"#128568"},locationText:{fontSize:10,fontWeight:"700",color:"#128568"},primaryButton:{height:47,borderRadius:8,backgroundColor:"#128568",alignItems:"center",justifyContent:"center",marginTop:15},primaryText:{fontSize:12,color:"#fff",fontWeight:"800"},disabled:{opacity:.6},privacy:{fontSize:8,lineHeight:14,color:"#9aa5ad",marginTop:10},
 error:{backgroundColor:"#fff0ed",borderColor:"#f1d7d1",borderWidth:1,padding:12,borderRadius:8,marginBottom:12},errorText:{fontSize:10,color:"#a34e40"},
 offlineBanner:{backgroundColor:"#fff8e8",borderColor:"#ead9aa",borderWidth:1,padding:12,borderRadius:8,marginBottom:12},offlineTitle:{fontSize:9,fontWeight:"900",letterSpacing:.8,color:"#856b2c"},offlineText:{fontSize:9,lineHeight:14,color:"#7b704f",marginTop:5},resultsHeader:{flexDirection:"row",justifyContent:"space-between",alignItems:"center"},sectionTitle:{fontSize:13,fontWeight:"800",color:"#253a4b"},muted:{fontSize:9,color:"#8c99a4",marginTop:4},refresh:{fontSize:10,color:"#128568",fontWeight:"800"},toggleRow:{flexDirection:"row",alignItems:"center",gap:8,marginTop:15,marginBottom:10},toggle:{width:31,height:18,borderRadius:9,backgroundColor:"#d5dcdf",padding:2,justifyContent:"center"},toggleOn:{backgroundColor:"#128568"},toggleKnob:{width:14,height:14,borderRadius:7,backgroundColor:"#fff"},knobOn:{alignSelf:"flex-end"},toggleText:{fontSize:9,color:"#70808d"},notice:{fontSize:9,color:"#39765e",backgroundColor:"#eff8f3",padding:9,borderRadius:7,marginBottom:10,lineHeight:14},
 navigationControls:{borderTopWidth:1,borderTopColor:"#edf0f1",paddingTop:12,marginTop:8},startNavButton:{height:43,borderRadius:8,backgroundColor:"#183e58",alignItems:"center",justifyContent:"center"},stopNavButton:{height:40,borderRadius:8,backgroundColor:"#fff0ed",alignItems:"center",justifyContent:"center",borderWidth:1,borderColor:"#f0d7d1"},stopNavText:{fontSize:11,color:"#a34e40",fontWeight:"800"},liveStatus:{fontSize:9,color:"#128568",fontWeight:"700",marginTop:9},navigationMessage:{fontSize:9,lineHeight:15,color:"#647786",marginTop:8},recalculateButton:{padding:10,backgroundColor:"#eef6fb",borderRadius:7,marginTop:8,alignItems:"center"},recalculateText:{fontSize:10,color:"#2368a0",fontWeight:"800"},routeOption:{borderWidth:1,borderColor:"#e6ecee",borderRadius:9,padding:12,marginBottom:8},routeSelected:{borderColor:"#128568",backgroundColor:"#f2faf6"},routeTop:{flexDirection:"row",justifyContent:"space-between",alignItems:"center"},routeName:{fontSize:9,fontWeight:"800",color:"#435969",letterSpacing:.5},eta:{fontSize:17,fontWeight:"900",color:"#183548"},routeMeta:{fontSize:9,color:"#6f808d",marginTop:6},routeQuality:{fontSize:8,color:"#91a0aa",marginTop:5},maneuvers:{borderTopWidth:1,borderTopColor:"#edf0f1",paddingTop:12,marginTop:12},maneuver:{paddingVertical:8,borderBottomWidth:1,borderBottomColor:"#f0f2f3"},maneuverInstruction:{fontSize:10,fontWeight:"800",color:"#128568"},conditions:{borderTopWidth:1,borderTopColor:"#edf0f1",paddingTop:14,marginTop:8},warning:{fontSize:9,color:"#a45e2c",lineHeight:15,marginTop:8},good:{fontSize:9,color:"#668775",marginTop:8},segment:{borderTopWidth:1,borderTopColor:"#f0f2f3",paddingTop:8,marginTop:8},segmentName:{fontSize:9,color:"#405568"},segmentMeta:{fontSize:8,color:"#8b98a2",marginTop:3},
 mapCard:{backgroundColor:"#fff",borderRadius:14,borderWidth:1,borderColor:"#e7edef",overflow:"hidden",marginBottom:14},mapHeading:{paddingHorizontal:15,paddingVertical:13,flexDirection:"row",justifyContent:"space-between",alignItems:"center"},mapTag:{fontSize:8,color:"#8b99a4",letterSpacing:1,fontWeight:"800"},map:{height:310,backgroundColor:"#eaf0ee"},disclaimer:{padding:14,backgroundColor:"#fbfaf5",borderWidth:1,borderColor:"#eee8d9",borderRadius:9,marginBottom:14},disclaimerTitle:{fontSize:10,fontWeight:"800",color:"#7c6a3f"},disclaimerText:{fontSize:9,lineHeight:15,color:"#887e68",marginTop:5},bottom:{padding:10,alignItems:"center",borderTopWidth:1,borderTopColor:"#e8edef",backgroundColor:"#fff"},bottomText:{fontSize:8,letterSpacing:1,color:"#9aa5ad",fontWeight:"700"}
});
