`timescale 1ns/1ps

module h_mult_approx_8bit_tb;

    reg signed [7:0] a;
    reg signed [7:0] b;

    wire signed [15:0] product;

    h_mult_approx_8bit uut (
        .a(a),
        .b(b),
        .product(product)
    );

    initial begin

        $monitor("A=%d B=%d | Approx Product=%d",
                 a, b, product);

        a = 8'sd3;
        b = 8'sd4;
        #10;

        a = -8'sd3;
        b = 8'sd4;
        #10;

        a = 8'sd5;
        b = -8'sd6;
        #10;

        a = -8'sd5;
        b = -8'sd6;
        #10;

        a = 8'sd25;
        b = 8'sd10;
        #10;

        a = -8'sd25;
        b = 8'sd10;
        #10;

        a = 8'sd127;
        b = 8'sd2;
        #10;

        a = -8'sd128;
        b = -8'sd128;
        #10;

        $finish;

    end

endmodule
