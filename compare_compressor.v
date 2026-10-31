`timescale 1ns/1ps

module compare_compressor;

    reg x1, x2, x3, x4, cin;

    wire exact_sum;
    wire exact_carry;
    wire exact_cout;

    wire approx_sum;
    wire approx_carry;
    wire approx_cout;

    integer i;
    integer exact_value;
    integer approx_value;
    integer error;

    compressor_4to2 exact_unit (
        .x1(x1),
        .x2(x2),
        .x3(x3),
        .x4(x4),
        .cin(cin),
        .sum(exact_sum),
        .carry(exact_carry),
        .cout(exact_cout)
    );

    approx_compressor_4to2 approx_unit (
        .x1(x1),
        .x2(x2),
        .x3(x3),
        .x4(x4),
        .cin(cin),
        .sum(approx_sum),
        .carry(approx_carry),
        .cout(approx_cout)
    );

    initial begin

        $display("X1 X2 X3 X4 Cin | Exact Approx Error");
        $display("-------------------------------------");

        for (i = 0; i < 32; i = i + 1) begin

            {x1,x2,x3,x4,cin} = i;

            #1;

            exact_value =
                exact_sum +
                2*exact_carry +
                2*exact_cout;

            approx_value =
                approx_sum +
                2*approx_carry +
                2*approx_cout;

            error = exact_value - approx_value;

            $display("%b  %b  %b  %b  %b  |   %0d      %0d     %0d",
                     x1,x2,x3,x4,cin,
                     exact_value,
                     approx_value,
                     error);
        end

        $finish;

    end

endmodule