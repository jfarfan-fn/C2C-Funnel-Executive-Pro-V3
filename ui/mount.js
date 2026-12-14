export default function mount({parentElement, data, setTriggerValue}) {
    const host = parentElement.querySelector(".executive");
    const {
        mode, result, filters
    } = data;
    const signature = JSON.stringify(data);
    if (host.dataset.rendered === signature) return;
    host.dataset.rendered = signature;
    const newHost = host.cloneNode(true);
    for (const id of ["cards", "charts", "personal-content", "status", "expanded-content", "expanded-controls"]) {
        newHost.querySelector("#" + id).replaceChildren();
    }
    const dialog = newHost.querySelector("#expanded");
    dialog.removeAttribute("open");
    dialog.className = "";
    newHost.querySelector("#expanded-content").className = "";
    const tip = newHost.querySelector("#tip");
    newHost.append(tip);
    tip.hidden = true;
    host.replaceWith(newHost);
    for (const [id, value] of Object.entries(filters)) {
        const input = newHost.querySelector("#" + id);
        if (input) input.value = value ?? "";
    }
    newHost.addEventListener("pointermove", event => {
        const mark = event.target.closest("[data-tip]");
        tip.hidden = !mark;
        if (!mark) return;
        (mark.closest("dialog") || newHost).append(tip);
        tip.textContent = mark.dataset.tip;
        tip.style.left = Math.max(4, Math.min(event.clientX + 14, innerWidth - tip.offsetWidth - 8)) + "px";
        tip.style.top = Math.max(4, Math.min(event.clientY + 14, innerHeight - tip.offsetHeight - 8)) + "px";
    });
    newHost.addEventListener("pointerleave", () => { tip.hidden = true; });
    newHost.querySelector("#full").onclick = async () => {
        try {
            if (document.fullscreenElement) await document.exitFullscreen();
            else await newHost.requestFullscreen();
        } catch {
            newHost.querySelector("#status").textContent = "Pantalla completa no disponible.";
        }
    };
    if (!result) return;
    if (mode === "horas" || mode === "asesores") {
        hoursView(newHost, data, request => setTriggerValue("export", request));
    } else {
        operations(newHost, data);
    }
}
