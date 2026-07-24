# =============================================================================
# यह कोड आपके app.py में "चरण 6: Authenticated Frame" वाले
#     else:
# के ठीक बाद, col_main_title/col_refresh_panel वाली लाइन से पहले डालें।
# =============================================================================

else:
    # ---------------------------------------------------------------------
    # ✅ नई सुविधा: पहली बार लॉगिन पर अनिवार्य पासवर्ड बदलना
    # ---------------------------------------------------------------------
    if st.session_state.get("must_change_password", False):
        col_pc1, col_pc2, col_pc3 = st.columns([1, 2, 1])
        with col_pc2:
            st.markdown("<br>", unsafe_allow_html=True)
            st.warning("🔐 सुरक्षा हेतु आपको पहली बार लॉगिन पर अपना पासवर्ड अवश्य बदलना होगा।")
            with st.container(border=True):
                st.markdown("### 🔑 नया पासवर्ड सेट करें")
                new_pw1 = st.text_input("नया पासवर्ड", type="password", key="force_new_pw1")
                new_pw2 = st.text_input("नया पासवर्ड दोबारा दर्ज करें", type="password", key="force_new_pw2")

                st.caption("✅ पासवर्ड कम से कम 8 अक्षर का हो, और आसानी से अंदाज़ा न लगाया जा सके ऐसा रखें।")

                if st.button("✅ पासवर्ड सेव करें और आगे बढ़ें", use_container_width=True, type="primary"):
                    if not new_pw1 or not new_pw2:
                        st.error("❌ कृपया दोनों फ़ील्ड भरें।")
                    elif len(new_pw1) < 8:
                        st.error("❌ पासवर्ड कम से कम 8 अक्षर का होना चाहिए।")
                    elif new_pw1 != new_pw2:
                        st.error("❌ दोनों पासवर्ड मेल नहीं खा रहे।")
                    elif new_pw1 in ("password", "12345678", new_pw1.lower() == "thana@1234"):
                        st.error("❌ कृपया कोई मज़बूत, अनुमान न लगाया जा सकने वाला पासवर्ड चुनें।")
                    else:
                        success = change_user_password(st.session_state.user_id, new_pw1)
                        if success:
                            st.session_state.must_change_password = False
                            st.success("🎉 पासवर्ड सफलतापूर्वक बदल दिया गया! पोर्टल खुल रहा है...")
                            time.sleep(1.2)
                            st.rerun()
                        else:
                            st.error("❌ पासवर्ड सेव नहीं हो सका, कृपया दोबारा प्रयास करें।")
        st.stop()   # ⚠️ जब तक पासवर्ड न बदले, नीचे का बाकी पूरा पोर्टल (सारे टैब्स) नहीं दिखेगा

    # ---------------------------------------------------------------------
    # यहाँ से आपका मौजूदा कोड ज्यों का त्यों चलता रहेगा:
    # col_main_title, col_refresh_panel, col_logout_panel = st.columns([7, 1.5, 1.5])
    # ... आदि आदि (कुछ नहीं बदलना)
    # ---------------------------------------------------------------------
