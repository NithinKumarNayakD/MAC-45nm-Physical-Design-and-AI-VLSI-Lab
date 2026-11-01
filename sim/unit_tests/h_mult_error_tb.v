`timescale 1ns/1ps

module h_mult_error_tb;

    integer a;
    integer b;

    integer exact_value;
    integer approx_value;
    integer error;

    integer total_cases;
    integer error_cases;
    integer total_abs_error;
    integer max_error;

    real ER;
    real MED;

    reg signed [7:0] a_reg;
    reg signed [7:0] b_reg;

    wire signed [15:0] exact_product;
    wire signed [15:0] approx_product;

    h_mult_8bit exact_unit (
        .a(a_reg),
        .b(b_reg),
        .product(exact_product)
    );

    h_mult_approx_8bit approx_unit (
        .a(a_reg),
        .b(b_reg),
        .product(approx_product)
    );

    initial begin

        total_cases = 0;
        error_cases = 0;
        total_abs_error = 0;
        max_error = 0;

        for (a = -128; a <= 127; a = a + 1) begin

            for (b = -128; b <= 127; b = b + 1) begin

                a_reg = a;
                b_reg = b;

                #1;

                exact_value = exact_product;
                approx_value = approx_product;

                error = exact_value - approx_value;

                total_cases = total_cases + 1;

                if (error != 0)
                    error_cases = error_cases + 1;

                if (error < 0)
                    total_abs_error = total_abs_error - error;
                else
                    total_abs_error = total_abs_error + error;

                if ((error < 0 ? -error : error) > max_error)
                    max_error = (error < 0 ? -error : error);

            end

        end

        ER = (error_cases * 100.0) / total_cases;

        MED = total_abs_error * 1.0 / total_cases;

        $display("");
        $display("========================================");
        $display("       H-MULT ERROR ANALYSIS");
        $display("========================================");
        $display("Total test cases       = %0d", total_cases);
        $display("Erroneous cases        = %0d", error_cases);
        $display("Error Rate (ER)        = %0.4f %%", ER);
        $display("Mean Error Distance    = %0.4f", MED);
        $display("Maximum Absolute Error = %0d", max_error);
        $display("========================================");

        $finish;

    end

endmodule