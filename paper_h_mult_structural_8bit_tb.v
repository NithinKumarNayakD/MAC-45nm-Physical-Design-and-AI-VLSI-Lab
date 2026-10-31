`timescale 1ns/1ps

module paper_h_mult_structural_8bit_tb;

    reg signed [7:0] a;
    reg signed [7:0] b;

    wire signed [15:0] product;

    paper_h_mult_structural_8bit dut (
        .a(a),
        .b(b),
        .product(product)
    );

    initial begin

        a = 8'sd3;
        b = 8'sd4;
        #10;
        $display("A=%4d B=%4d | Product=%6d", a,b,product);

        a = -8'sd3;
        b = 8'sd4;
        #10;
        $display("A=%4d B=%4d | Product=%6d", a,b,product);

        a = 8'sd5;
        b = -8'sd6;
        #10;
        $display("A=%4d B=%4d | Product=%6d", a,b,product);

        a = -8'sd5;
        b = -8'sd6;
        #10;
        $display("A=%4d B=%4d | Product=%6d", a,b,product);

        a = 8'sd25;
        b = 8'sd10;
        #10;
        $display("A=%4d B=%4d | Product=%6d", a,b,product);

        a = -8'sd25;
        b = 8'sd10;
        #10;
        $display("A=%4d B=%4d | Product=%6d", a,b,product);

        a = 8'sd127;
        b = 8'sd2;
        #10;
        $display("A=%4d B=%4d | Product=%6d", a,b,product);

        a = -8'sd128;
        b = 8'sd1;
        #10;
        $display("A=%4d B=%4d | Product=%6d", a,b,product);

        a = -8'sd128;
        b = -8'sd128;
        #10;
        $display("A=%4d B=%4d | Product=%6d", a,b,product);

        $finish;

    end

endmodule