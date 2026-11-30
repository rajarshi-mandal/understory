export type Theme = "light" | "dark";

export const THEME_STORAGE_KEY = "understory-theme";

export const themeInitScript = `(()=>{try{var d=document.documentElement,k="${THEME_STORAGE_KEY}",m=matchMedia("(prefers-color-scheme: dark)"),s=localStorage.getItem(k);d.dataset.theme=s==="light"||s==="dark"?s:m.matches?"dark":"light";m.addEventListener("change",function(e){if(!localStorage.getItem(k))d.dataset.theme=e.matches?"dark":"light"})}catch(e){}})()`;
