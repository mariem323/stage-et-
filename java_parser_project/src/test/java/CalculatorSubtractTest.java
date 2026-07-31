import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Disabled;
import static org.junit.jupiter.api.Assertions.*;

public class CalculatorSubtractTest {

    private Calculator calculator;

    @Test
    public void testSubtractPositiveNumbers() {
        calculator = new Calculator();
        assertEquals(5, calculator.subtract(10, 5), "10 - 5 should be 5");
    }

    @Test
    public void testSubtractNegativeNumbers() {
        calculator = new Calculator();
        assertEquals(-3, calculator.subtract(-2, 1), "-2 - 1 should be -3");
    }

    @Test
    public void testSubtractZeroFromPositiveNumber() {
        calculator = new Calculator();
        assertEquals(5, calculator.subtract(5, 0), "5 - 0 should be 5");
    }

    @Test
    public void testSubtractZeroFromNegativeNumber() {
        calculator = new Calculator();
        assertEquals(-5, calculator.subtract(-5, 0), "-5 - 0 should be -5");
    }

    @Test
    public void testSubtractPositiveNumberFromZero() {
        calculator = new Calculator();
        assertEquals(-3, calculator.subtract(0, 3), "0 - 3 should be -3");
    }

    @Test
    public void testSubtractNegativeNumberFromZero() {
        calculator = new Calculator();
        assertEquals(2, calculator.subtract(0, -2), "0 - (-2) should be 2");
    }

    @Test
    public void testSubtractBoundaryValuePositiveIntegers() {
        calculator = new Calculator();
        int maxInt = Integer.MAX_VALUE;
        assertEquals(maxInt - 1, calculator.subtract(maxInt, 1), "Integer.MAX_VALUE - 1 should be Integer.MAX_VALUE - 1");
    }

    @Test
    public void testSubtractBoundaryValueNegativeIntegers() {
        calculator = new Calculator();
        int minInt = Integer.MIN_VALUE;
        assertEquals(minInt + 1, calculator.subtract(minInt, -1), "Integer.MIN_VALUE - (-1) should be Integer.MIN_VALUE + 1");
    }

}