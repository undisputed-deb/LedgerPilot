package dev.ledgerpilot.payments;

import com.fasterxml.jackson.annotation.JsonAutoDetect;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import jakarta.persistence.Version;
import java.time.OffsetDateTime;

@Entity
@Table(schema = "ledger", name = "transactions")
@JsonAutoDetect(fieldVisibility = JsonAutoDetect.Visibility.ANY)
class Transaction {
    @Id
    String id;
    String customerId;
    long amountCents;
    String currency;
    String merchant;
    String status;
    String declineReason;
    int riskScore;
    OffsetDateTime createdAt;
    @Version // the DB trigger bumps to the same old+1 value
    long version;
}
