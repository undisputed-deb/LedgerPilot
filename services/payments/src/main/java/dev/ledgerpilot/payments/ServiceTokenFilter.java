package dev.ledgerpilot.payments;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

/** Every request except /health needs X-Service-Token == PAYMENTS_SERVICE_TOKEN. */
@Component
class ServiceTokenFilter extends OncePerRequestFilter {
    private final byte[] token;

    ServiceTokenFilter(@Value("${PAYMENTS_SERVICE_TOKEN}") String token) {
        if (token.isBlank()) throw new IllegalStateException("PAYMENTS_SERVICE_TOKEN is empty");
        this.token = token.getBytes(StandardCharsets.UTF_8);
    }

    @Override
    protected boolean shouldNotFilter(HttpServletRequest req) {
        // deny by default: a prefix match could be dodged with path tricks such as /v1;x/
        return req.getRequestURI().equals("/health");
    }

    @Override
    protected void doFilterInternal(HttpServletRequest req, HttpServletResponse res, FilterChain chain)
            throws ServletException, IOException {
        String given = req.getHeader("X-Service-Token");
        if (given != null && MessageDigest.isEqual(token, given.getBytes(StandardCharsets.UTF_8))) {
            chain.doFilter(req, res);
        } else {
            res.sendError(401, "bad service token");
        }
    }
}
