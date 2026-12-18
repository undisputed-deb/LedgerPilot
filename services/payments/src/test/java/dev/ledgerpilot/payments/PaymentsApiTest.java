package dev.ledgerpilot.payments;

import static org.assertj.core.api.Assertions.assertThat;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.jsonPath;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.web.servlet.MockMvc;
import org.testcontainers.containers.PostgreSQLContainer;
import org.testcontainers.utility.MountableFile;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.test.web.servlet.ResultActions;
import java.util.concurrent.CompletableFuture;

@SpringBootTest(properties = "PAYMENTS_SERVICE_TOKEN=test-token")
@AutoConfigureMockMvc
class PaymentsApiTest {
    static final PostgreSQLContainer<?> PG = new PostgreSQLContainer<>("postgres:16-alpine")
            // psql runs these; Testcontainers' own script splitter cannot handle $$ function bodies
            .withCopyFileToContainer(MountableFile.forClasspathResource("schema.sql"), "/docker-entrypoint-initdb.d/1.sql")
            .withCopyFileToContainer(MountableFile.forClasspathResource("hardening.sql"), "/docker-entrypoint-initdb.d/2.sql");
    static { PG.start(); }

    @DynamicPropertySource
    static void db(DynamicPropertyRegistry r) {
        // goes through DbConfig.parse like production; password/user are test-only
        r.add("DATABASE_URL", () -> "postgresql://%s:%s@%s:%d/%s?sslmode=disable".formatted(
                PG.getUsername(), PG.getPassword(), PG.getHost(), PG.getFirstMappedPort(), PG.getDatabaseName()));
    }

    @Autowired MockMvc mvc;

    @Test void parsesDatabaseUrl() {
        var j = DbConfig.parse("postgresql://postgres.abc:p%40ss:w@db.example.com:6543/postgres");
        assertThat(j.url()).isEqualTo("jdbc:postgresql://db.example.com:6543/postgres?sslmode=require");
        assertThat(j.user()).isEqualTo("postgres.abc");
        assertThat(j.password()).isEqualTo("p@ss:w");
    }

    @Test void healthNeedsNoToken() throws Exception {
        mvc.perform(get("/health")).andExpect(status().isOk()).andExpect(jsonPath("$.status").value("ok"));
    }

    @Test void rejectsMissingOrBadToken() throws Exception {
        mvc.perform(get("/v1/transactions/TXN-1001")).andExpect(status().isUnauthorized());
        mvc.perform(get("/v1/transactions/TXN-1001").header("X-Service-Token", "nope")).andExpect(status().isUnauthorized());
    }

    @Test void getsAndLists() throws Exception {
        mvc.perform(get("/v1/transactions/TXN-1001").header("X-Service-Token", "test-token"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.status").value("declined"))
                .andExpect(jsonPath("$.amountCents").value(5000)).andExpect(jsonPath("$.declineReason").value("risk"));
        mvc.perform(get("/v1/transactions/NOPE").header("X-Service-Token", "test-token")).andExpect(status().isNotFound());
        mvc.perform(get("/v1/transactions?status=held&limit=1").header("X-Service-Token", "test-token"))
                .andExpect(status().isOk()).andExpect(jsonPath("$.length()").value(1));
    }

    @Test void releaseHoldIsIdempotent() throws Exception {
        for (int i = 0; i < 2; i++) // second call replays, would be 409 otherwise
            mvc.perform(post("/v1/transactions/TXN-1002/release-hold").header("X-Service-Token", "test-token")
                            .header("Idempotency-Key", "k-rel"))
                    .andExpect(status().isOk()).andExpect(jsonPath("$.status").value("released"));
        mvc.perform(post("/v1/transactions/TXN-1002/release-hold").header("X-Service-Token", "test-token")
                .header("Idempotency-Key", "k-rel-2")).andExpect(status().isConflict());
    }

    @Test void refundRulesAndErrors() throws Exception {
        mvc.perform(post("/v1/transactions/TXN-1003/refund").header("X-Service-Token", "test-token")
                .header("Idempotency-Key", "k-ref")).andExpect(status().isOk()).andExpect(jsonPath("$.status").value("refunded"));
        mvc.perform(post("/v1/transactions/TXN-1003/refund").header("X-Service-Token", "test-token")
                .header("Idempotency-Key", "k-ref-2")).andExpect(status().isConflict());
        mvc.perform(post("/v1/transactions/TXN-1001/refund").header("X-Service-Token", "test-token")
                .header("Idempotency-Key", "k-ref-3")).andExpect(status().isConflict());
        mvc.perform(post("/v1/transactions/NOPE/refund").header("X-Service-Token", "test-token")
                .header("Idempotency-Key", "k-ref-4")).andExpect(status().isNotFound());
        mvc.perform(post("/v1/transactions/TXN-1004/refund").header("X-Service-Token", "test-token"))
                .andExpect(status().isBadRequest());
        mvc.perform(post("/v1/transactions/TXN-1004/refund")).andExpect(status().isUnauthorized());
    }

    private ResultActions act(String id, String action, String key, Object version) throws Exception {
        var req = post("/v1/transactions/" + id + "/" + action).header("X-Service-Token", "test-token").header("Idempotency-Key", key);
        if (version != null) req.header("X-Expected-Version", version.toString());
        return mvc.perform(req);
    }

    private void expectStale(ResultActions r) throws Exception {
        r.andExpect(status().isConflict()).andExpect(jsonPath("$.error").value("STALE_PROPOSAL"))
                .andExpect(jsonPath("$.message").value("Transaction state changed since proposal was created."));
    }

    @Test void versionIsChecked() throws Exception {
        mvc.perform(get("/v1/transactions/TXN-1006").header("X-Service-Token", "test-token"))
                .andExpect(jsonPath("$.version").value(1));
        expectStale(act("TXN-1006", "release-hold", "v-1", 7));
        act("TXN-1006", "release-hold", "v-2", 1).andExpect(status().isOk()).andExpect(jsonPath("$.version").value(2));
        // replay wins over the now-outdated expected version
        act("TXN-1006", "release-hold", "v-2", 1).andExpect(status().isOk()).andExpect(jsonPath("$.version").value(2));
        mvc.perform(get("/v1/transactions/TXN-1006").header("X-Service-Token", "test-token"))
                .andExpect(jsonPath("$.version").value(2));
        // right version, wrong state, header present
        expectStale(act("TXN-1006", "release-hold", "v-3", 2));
    }

    @Test void riskRuleBlocks() throws Exception {
        expectStale(act("TXN-1005", "release-hold", "r-1", 1));
        expectStale(act("TXN-1005", "release-hold", "r-2", null));
        expectStale(act("TXN-1008", "refund", "r-3", 1));
    }

    @Test void concurrentReleasesApplyOnce() throws Exception {
        var calls = java.util.stream.IntStream.range(0, 2).mapToObj(i -> CompletableFuture.supplyAsync(() -> {
            try {
                return act("TXN-1007", "release-hold", "c-" + i, 1).andReturn().getResponse().getStatus();
            } catch (Exception e) {
                throw new IllegalStateException(e);
            }
        })).toList();
        org.assertj.core.api.Assertions.assertThat(calls.stream().map(CompletableFuture::join).sorted().toList())
                .containsExactly(200, 409);
    }

    @Autowired JdbcClient db;

    private ResultActions verifyAudit() throws Exception {
        return mvc.perform(get("/audit/verify").header("X-Service-Token", "test-token")).andExpect(status().isOk());
    }

    @Test void auditVerifyDetectsTampering() throws Exception {
        mvc.perform(get("/audit/verify")).andExpect(status().isUnauthorized());
        verifyAudit().andExpect(jsonPath("$.valid").value(true)).andExpect(jsonPath("$.checked_entries").value(0));
        for (int i = 0; i < 3; i++)
            db.sql("insert into ledger.audit_log(actor, event, detail) values ('a', 'e', '{\"n\":1}')").update();
        verifyAudit().andExpect(jsonPath("$.valid").value(true)).andExpect(jsonPath("$.checked_entries").value(3))
                .andExpect(jsonPath("$.first_invalid_id").doesNotExist());
        long second = db.sql("select id from ledger.audit_log order by id offset 1 limit 1").query(Long.class).single();
        db.sql("update ledger.audit_log set detail = '{\"n\":2}' where id = :id").param("id", second).update();
        verifyAudit().andExpect(jsonPath("$.valid").value(false)).andExpect(jsonPath("$.first_invalid_id").value((int) second))
                .andExpect(jsonPath("$.checked_entries").value(2));
        // deleting an entry breaks the link of the next one
        long third = db.sql("select id from ledger.audit_log order by id offset 2 limit 1").query(Long.class).single();
        db.sql("delete from ledger.audit_log where id = :id").param("id", second).update();
        verifyAudit().andExpect(jsonPath("$.valid").value(false)).andExpect(jsonPath("$.first_invalid_id").value((int) third));
    }
}
