package dev.ledgerpilot.payments;

import java.util.List;
import org.springframework.data.domain.Limit;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;

interface Transactions extends JpaRepository<Transaction, String> {
    @Query("select t from Transaction t where (:status is null or t.status = :status) order by t.createdAt desc")
    List<Transaction> search(String status, Limit limit);
}
