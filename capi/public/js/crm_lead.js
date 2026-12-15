// Bootstrap deactivates only the first active pane. A hidden default tab can
// leave a second pane active when Desk selects the first visible CRM Lead tab.
frappe.ui.form.on("CRM Lead", {
    refresh(frm) {
        const tabs = frm.layout.tabs;
        if (!tabs?.length) return;

        function sync_active_pane() {
            const selected = tabs.find(tab =>
                !tab.is_hidden() && tab.tab_link.find(".nav-link").hasClass("active")
            );
            if (!selected) return;
            for (const tab of tabs) {
                tab.wrapper.toggleClass("active", tab === selected);
            }
        }

        $(frm.wrapper)
            .off("shown.bs.tab.capi_lead_layout", ".form-tabs .nav-link")
            .on("shown.bs.tab.capi_lead_layout", ".form-tabs .nav-link", sync_active_pane);
        sync_active_pane();
    },
});
