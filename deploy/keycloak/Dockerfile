# Keycloak 26.x with the pinned email-OTP extension and the `spectrum` login theme (D-029).
# The jar is committed with its SHA-256 so air-gapped builds work and a changed file fails the build.
FROM alpine:3.22 AS verify
WORKDIR /providers
COPY providers/ /providers/
RUN sha256sum -c SHA256SUMS

FROM quay.io/keycloak/keycloak:26.8.2
COPY --from=verify /providers/email-otp-authenticator-v1.8.1-kc-26.8.1.jar /opt/keycloak/providers/
COPY themes/spectrum /opt/keycloak/themes/spectrum
ENV KC_DB=postgres KC_HEALTH_ENABLED=true KC_HTTP_RELATIVE_PATH=/auth
RUN /opt/keycloak/bin/kc.sh build --features=recovery-codes
ENTRYPOINT ["/opt/keycloak/bin/kc.sh"]
