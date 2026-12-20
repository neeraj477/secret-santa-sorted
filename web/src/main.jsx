import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import "@cloudscape-design/global-styles/index.css";
import { applyMode, Mode } from "@cloudscape-design/global-styles";
import TopNavigation from "@cloudscape-design/components/top-navigation";
import AppLayout from "@cloudscape-design/components/app-layout";
import BreadcrumbGroup from "@cloudscape-design/components/breadcrumb-group";
import Flashbar from "@cloudscape-design/components/flashbar";
import Home from "./views/Home.jsx";
import Join from "./views/Join.jsx";
import Admin from "./views/Admin.jsx";
import Me from "./views/Me.jsx";
import { store } from "./api.js";
import { Snowfall } from "./winter.jsx";

function useHash() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const f = () => { setHash(location.hash); window.scrollTo(0, 0); };
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);
  return hash;
}

function App() {
  const hash = useHash();
  const [, view, gid, tok] = hash.split("/");
  const [dark, setDark] = useState(store("ss-dark") ?? false);
  const [snow, setSnow] = useState(store("ss-snow") ?? true);
  const [flash, setFlash] = useState([]);
  const [crumb, setCrumb] = useState(null);

  useEffect(() => { applyMode(dark ? Mode.Dark : Mode.Light); store("ss-dark", dark); }, [dark]);
  useEffect(() => { store("ss-snow", snow); }, [snow]);
  useEffect(() => { setFlash([]); setCrumb(null); }, [hash]);

  const notify = (type, content) => {
    const id = String(Date.now());
    setFlash([{ id, type, content, dismissible: true, onDismiss: () => setFlash((f) => f.filter((x) => x.id !== id)) }]);
  };
  const ctx = { notify, setCrumb };

  let content;
  if (view === "join") content = <Join key={hash} gid={gid} {...ctx} />;
  else if (view === "admin") content = <Admin key={hash} gid={gid} token={tok} {...ctx} />;
  else if (view === "me") content = <Me key={hash} gid={gid} token={tok} {...ctx} />;
  else content = <Home {...ctx} />;

  const crumbs = [{ text: "Secret Santa, Sorted", href: "#/" }];
  if (crumb) crumbs.push(...crumb);

  return (
    <>
      <Snowfall on={snow} dark={dark} />
      <div id="top-nav" style={{ position: "sticky", top: 0, zIndex: 1002 }}>
        <TopNavigation
          identity={{ href: "#/", title: "Secret Santa, Sorted", logo: { src: "./logo.svg", alt: "Gift" } }}
          utilities={[
            { type: "button", text: snow ? "❄ Snow on" : "Snow off", onClick: () => setSnow((x) => !x) },
            {
              type: "button",
              text: dark ? "Light mode" : "Dark mode",
              onClick: () => setDark((d) => !d),
            },
            {
              type: "button",
              text: "GitHub",
              href: "https://github.com/neeraj477/secret-santa-sorted",
              external: true,
              externalIconAriaLabel: " (opens in a new tab)",
            },
          ]}
        />
        <div className="ss-candy" aria-hidden="true" />
      </div>
      <AppLayout
        headerSelector="#top-nav"
        navigationHide
        toolsHide
        contentType="default"
        breadcrumbs={<BreadcrumbGroup items={crumbs} onFollow={() => {}} />}
        notifications={<Flashbar items={flash} />}
        content={content}
      />
    </>
  );
}

// Apply the saved theme before the first paint, so dark-mode users don't see a white flash.
applyMode(store("ss-dark") ? Mode.Dark : Mode.Light);
createRoot(document.getElementById("root")).render(<App />);
