import contextlib, io
import pandas as pd
import streamlit as st
import aktiefisken as af

st.set_page_config(page_title="Aktiefisken", page_icon="🐟")
st.title("🐟 Aktiefisken")

demo = st.sidebar.toggle("Demodata (påhittad)", False)

@st.cache_data(ttl=60, show_spinner="Hämtar kurser...")
def ladda(period, demo):
    try:
        return af.ladda(period, demo)
    except SystemExit as e:
        raise RuntimeError(str(e))

if st.button("Uppdatera"):
    st.cache_data.clear()

try:
    data = ladda("2y", demo)
except RuntimeError as e:
    st.error(str(e))
    st.stop()

ix = data[af.INDEX][1]
rader, detaljer = [], {}
for namn, (d, p) in data.items():
    if namn == af.INDEX:
        continue
    u = af.utvardera(p, ix)
    if not u:
        continue
    rader.append({"Aktie": namn, "Eval": round(u[0], 1), "Omdöme": af.omdome(u[0]),
                  "Kurs": round(p[-1], 2), "Idag %": round((p[-1] / p[-2] - 1) * 100, 1),
                  "Datum": str(d[-1])})
    detaljer[namn] = (d, p, u)

if not rader:
    st.error("Ingen aktie hade tillräckligt med data.")
    st.stop()

tabell = pd.DataFrame(rader).sort_values("Eval", ascending=False)
if demo:
    st.warning("Demodata: kurserna är påhittade.")
bast = tabell.iloc[0]
st.metric("Bästa draget", bast["Aktie"], f"eval {bast['Eval']:+.1f}", delta_color="off")
st.dataframe(tabell, hide_index=True, use_container_width=True)

val = st.selectbox("Gå in på en aktie", tabell["Aktie"])
d, p, (s, delar, r, vol) = detaljer[val]
st.subheader(f"{val}: {af.omdome(s)} ({s:+.1f})")
st.line_chart(pd.DataFrame({"Kurs (utdelningsjusterad)": p[-250:]}, index=pd.to_datetime(d[-250:])))
st.table(pd.DataFrame({"Poäng": [f"{v:+.1f}" for v in delar.values()]}, index=list(delar)))
st.caption(f"RSI {r:.0f} · volatilitet {vol:.0%}")

if st.button("Kör backtest"):
    ut = io.StringIO()
    try:
        with contextlib.redirect_stdout(ut):
            af.backtest(demo)
        st.code(ut.getvalue())
    except SystemExit as e:
        st.error(str(e))

st.caption("Kurser från Yahoo Finance, kan vara fördröjda. Inte finansiell rådgivning.")
